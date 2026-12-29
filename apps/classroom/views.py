import asyncio
import json
import logging
import re
from pathlib import Path, PurePosixPath
from uuid import uuid4

from asgiref.sync import async_to_sync
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.http import Http404, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.shortcuts import render
from django.core.handlers.asgi import ASGIRequest
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from livekit import api
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from django.contrib.auth import get_user_model

from .models import LessonNotes, LessonRecording, LiveKitEvent, LiveSession, SessionParticipant
from .serializers import LessonNotesSerializer, LessonRecordingSerializer, LiveSessionSerializer, SessionParticipantSerializer
from .services import (
    can_access_session,
    close_livekit_room,
    disconnect_media,
    ensure_livekit_room,
    issue_livekit_token,
    mute_participant_track,
    sessions_for_user,
    start_room_recording,
    stop_room_recording,
)


ALLOWED_NOTE_NODES = {'doc', 'paragraph', 'text', 'heading', 'bulletList', 'orderedList', 'listItem', 'codeBlock', 'hardBreak'}
ALLOWED_NOTE_MARKS = {'bold', 'italic', 'code'}
logger = logging.getLogger(__name__)


def _valid_note_attrs(kind, attrs):
    if not isinstance(attrs, dict):
        return False
    if not attrs:
        return True
    if kind == 'heading':
        level = attrs.get('level')
        return set(attrs) == {'level'} and type(level) is int and 1 <= level <= 6
    if kind == 'codeBlock':
        return set(attrs) == {'language'} and attrs['language'] in (None, 'python', 'javascript', 'sql')
    if kind == 'orderedList':
        return _valid_ordered_list_attrs(attrs)
    return False


def _valid_ordered_list_attrs(attrs):
    start = attrs.get('start', 1)
    return (
        set(attrs) <= {'start', 'type'} and type(start) is int
        and 1 <= start <= 100000 and attrs.get('type') is None
    )


def _valid_note_mark(mark):
    return (
        isinstance(mark, dict) and set(mark) == {'type'}
        and isinstance(mark['type'], str) and mark['type'] in ALLOWED_NOTE_MARKS
    )


def _valid_note_node(node, depth=0):
    if (depth > 20 or not isinstance(node, dict) or not isinstance(node.get('type'), str)
            or node['type'] not in ALLOWED_NOTE_NODES):
        return False
    if set(node) - {'type', 'content', 'text', 'attrs', 'marks'}:
        return False
    if 'text' in node and (node.get('type') != 'text' or not isinstance(node['text'], str)):
        return False
    return _valid_note_content(node, depth)


def _valid_note_content(node, depth):
    kind = node['type']
    if not _valid_note_attrs(kind, node.get('attrs', {})):
        return False
    marks = node.get('marks', [])
    children = node.get('content', [])
    if not isinstance(marks, list) or not isinstance(children, list) or (marks and kind != 'text'):
        return False
    return all(map(_valid_note_mark, marks)) and all(_valid_note_node(child, depth + 1) for child in children)


def _valid_notes_document(value):
    if not isinstance(value, dict) or value.get('type') != 'doc':
        return False
    try:
        size = len(json.dumps(value, ensure_ascii=False).encode('utf-8'))
    except (RecursionError, UnicodeError):
        return False
    return size <= 200_000 and _valid_note_node(value)


def _accessible_session(user, pk):
    session = get_object_or_404(
        LiveSession.objects.select_related('lesson__module__course', 'group__course', 'teacher'),
        pk=pk,
    )
    if not can_access_session(user, session):
        raise Http404
    return session


@ensure_csrf_cookie
def classroom_page(request, pk):
    if not request.user.is_authenticated:
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())
    session = _accessible_session(request.user, pk)
    recording = session.recordings.order_by('-created_at').first()
    return render(request, 'classroom/session.html', {
        'live_session': session,
        'recording': recording,
        'is_teacher': request.user.id == session.teacher_id,
    })


class SessionListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(LiveSessionSerializer(sessions_for_user(request.user), many=True).data)

    def post(self, request):
        if request.user.role != 'teacher':
            return Response(status=status.HTTP_403_FORBIDDEN)
        serializer = LiveSessionSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        session = serializer.save(teacher=request.user)
        AuditLog.objects.create(
            actor=request.user,
            action=AuditLog.Action.SESSION_CREATED,
            target_type='LiveSession',
            target_id=session.id,
        )
        return Response(LiveSessionSerializer(session).data, status=status.HTTP_201_CREATED)


class SessionStateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        session = _accessible_session(request.user, pk)
        return Response(LiveSessionSerializer(session).data)


class SessionStartView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if request.user.role != 'teacher':
            return Response(status=status.HTTP_403_FORBIDDEN)
        try:
            with transaction.atomic():
                session = get_object_or_404(LiveSession.objects.select_for_update(), pk=pk, teacher=request.user)
                if session.status == LiveSession.Status.ENDED:
                    return Response({'detail': 'Завершённое занятие нельзя запустить повторно.'}, status=409)
                if session.status == LiveSession.Status.SCHEDULED:
                    session.status = LiveSession.Status.ACTIVE
                    session.started_at = timezone.now()
                    session.recording_enabled = request.data.get('recording') is True
                    session.save(update_fields=['status', 'started_at', 'recording_enabled'])
                    AuditLog.objects.create(
                        actor=request.user, action=AuditLog.Action.SESSION_STARTED,
                        target_type='LiveSession', target_id=session.id,
                    )
        except IntegrityError:
            return Response({'detail': 'Уже идёт другое занятие.'}, status=409)
        return Response(LiveSessionSerializer(session).data)


class SessionEndView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if request.user.role != 'teacher':
            return Response(status=status.HTTP_403_FORBIDDEN)
        with transaction.atomic():
            session = get_object_or_404(LiveSession.objects.select_for_update(), pk=pk, teacher=request.user)
            if session.status != LiveSession.Status.ENDED:
                session.status = LiveSession.Status.ENDED
                session.ended_at = timezone.now()
                session.save(update_fields=['status', 'ended_at'])
                AuditLog.objects.create(
                    actor=request.user, action=AuditLog.Action.SESSION_ENDED,
                    target_type='LiveSession', target_id=session.id,
                )
            session.participants.filter(status=SessionParticipant.Status.PRESENT).update(
                status=SessionParticipant.Status.LEFT,
                left_at=timezone.now(),
            )
            recording = session.recordings.select_for_update().filter(
                status__in=[LessonRecording.Status.PENDING, LessonRecording.Status.RECORDING]
            ).order_by('-created_at').first()
            if recording and recording.egress_id:
                recording.status = LessonRecording.Status.PROCESSING
                recording.save(update_fields=['status'])
        cleanup_errors = []
        if recording and recording.egress_id:
            try:
                async_to_sync(stop_room_recording)(recording.egress_id)
            except Exception:
                _mark_stop_failure(recording.pk)
                cleanup_errors.append('Не удалось остановить Egress.')
        if settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET:
            try:
                async_to_sync(close_livekit_room)(session)
            except Exception:
                cleanup_errors.append('Не удалось закрыть медиакомнату.')
        data = LiveSessionSerializer(session).data
        if cleanup_errors:
            data['warnings'] = cleanup_errors
        return Response(data)


class SessionTokenView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        # Serialize bounded media provisioning with the transition to ENDED.
        _accessible_session(request.user, pk)
        get_object_or_404(LiveSession.objects.select_for_update(), pk=pk)
        session = _accessible_session(request.user, pk)
        if session.status != LiveSession.Status.ACTIVE:
            return Response({'detail': 'Токен выдаётся только для активного занятия.'}, status=409)
        if not session.group.is_active or not session.group.course.is_active:
            return Response({'detail': 'Курс или группа деактивированы.'}, status=403)
        if session.recording_enabled and not SessionParticipant.objects.filter(
            session=session, user=request.user, recording_consent_at__isnull=False,
        ).exists():
            if request.data.get('recording_consent') is not True:
                return Response({'detail': 'Для входа требуется согласие на запись.'}, status=403)
            SessionParticipant.objects.update_or_create(
                session=session, user=request.user,
                defaults={'recording_consent_at': timezone.now()},
            )
        try:
            token = issue_livekit_token(request.user, session)
        except ImproperlyConfigured as exc:
            return Response({'detail': str(exc)}, status=503)
        try:
            async_to_sync(ensure_livekit_room)(session.room_name)
        except Exception:
            return Response({'detail': 'Не удалось подготовить медиакомнату.'}, status=503)
        return Response(
            {'token': token, 'url': settings.LIVEKIT_URL, 'room': session.room_name},
            headers={'Cache-Control': 'no-store'},
        )


class SessionParticipantsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        session = _accessible_session(request.user, pk)
        return Response(SessionParticipantSerializer(session.participants.select_related('user'), many=True).data)


class ParticipantMuteView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, user_id):
        if request.user.role != 'teacher':
            return Response(status=403)
        session = _accessible_session(request.user, pk)
        if session.status != LiveSession.Status.ACTIVE:
            return Response({'detail': 'Занятие не активно.'}, status=409)
        participant = get_object_or_404(session.participants.select_related('user'), user_id=user_id)
        if participant.user.role != 'student':
            return Response({'detail': 'Можно отключать только микрофон ученика.'}, status=400)
        track_sid = request.data.get('track_sid', '')
        if not isinstance(track_sid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{4,128}', track_sid):
            return Response({'detail': 'Некорректный track SID.'}, status=400)
        if not settings.LIVEKIT_API_KEY or not settings.LIVEKIT_API_SECRET:
            return Response({'detail': 'LiveKit не настроен.'}, status=503)
        try:
            async_to_sync(mute_participant_track)(session, user_id, track_sid)
        except Exception:
            return Response({'detail': 'LiveKit не подтвердил отключение микрофона.'}, status=502)
        AuditLog.objects.create(
            actor=request.user,
            action=AuditLog.Action.PARTICIPANT_CHANGED,
            target_type='SessionParticipant',
            target_id=participant.id,
            details={'action': 'microphone_muted'},
        )
        return Response({'muted': True})


class SessionNotesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        session = _accessible_session(request.user, pk)
        notes, _ = LessonNotes.objects.get_or_create(session=session, defaults={'author': session.teacher})
        return Response(LessonNotesSerializer(notes).data)

    def put(self, request, pk):
        if request.user.role != 'teacher':
            return Response(status=status.HTTP_403_FORBIDDEN)
        session = _accessible_session(request.user, pk)
        content = request.data.get('content')
        expected_version = request.data.get('version')
        if not _valid_notes_document(content):
            return Response({'detail': 'Недопустимый формат или размер документа.'}, status=400)
        if type(expected_version) is not int or expected_version < 0:
            return Response({'detail': 'Требуется целая версия документа.'}, status=400)
        with transaction.atomic():
            session = LiveSession.objects.select_for_update().get(pk=session.pk)
            if session.status == LiveSession.Status.ENDED:
                return Response({'detail': 'Заметки завершённого занятия доступны для чтения.'}, status=409)
            notes, _ = LessonNotes.objects.select_for_update().get_or_create(
                session=session,
                defaults={'author': request.user},
            )
            if notes.version != expected_version:
                return Response(LessonNotesSerializer(notes).data, status=409)
            notes.content = content
            notes.version += 1
            notes.author = request.user
            notes.save(update_fields=['content', 'version', 'author', 'saved_at'])
        return Response(LessonNotesSerializer(notes).data)


class SessionRecordingView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        session = _accessible_session(request.user, pk)
        recording = session.recordings.order_by('-created_at').first()
        if recording is None:
            return Response({'detail': 'Запись ещё не создана.'}, status=404)
        if recording.status == LessonRecording.Status.READY and not _recording_file(
            recording.file_key, recording.size_bytes,
        ):
            recording.status = LessonRecording.Status.FAILED
            recording.error = 'Файл готовой записи недоступен.'
            LessonRecording.objects.filter(pk=recording.pk, status=LessonRecording.Status.READY).update(
                status=recording.status, error=recording.error,
            )
        return Response(LessonRecordingSerializer(recording).data)

    def post(self, request, pk):
        if request.user.role != 'teacher':
            return Response(status=status.HTTP_403_FORBIDDEN)
        session = _accessible_session(request.user, pk)
        recording = _ensure_recording(session.pk)
        if recording is None:
            return Response({'detail': 'Ожидается вход преподавателя с согласием на запись.'}, status=409)
        return Response(LessonRecordingSerializer(recording).data)

    def delete(self, request, pk):
        if request.user.role != 'teacher':
            return Response(status=status.HTTP_403_FORBIDDEN)
        session = _accessible_session(request.user, pk)
        with transaction.atomic():
            LiveSession.objects.select_for_update().get(id=session.id)
            recording = session.recordings.select_for_update().filter(
                status__in=[LessonRecording.Status.PENDING, LessonRecording.Status.RECORDING]
            ).order_by('-created_at').first()
            if recording is None:
                existing = session.recordings.order_by('-created_at').first()
                return Response(LessonRecordingSerializer(existing).data if existing else {}, status=200)
            if not recording.egress_id:
                recording.status = LessonRecording.Status.FAILED
                recording.error = 'Запуск Egress не был подтверждён.'
                recording.save(update_fields=['status', 'error'])
                return Response(LessonRecordingSerializer(recording).data)
            recording.status = LessonRecording.Status.PROCESSING
            recording.save(update_fields=['status'])
        try:
            async_to_sync(stop_room_recording)(recording.egress_id)
        except Exception:
            _mark_stop_failure(recording.pk)
            recording.refresh_from_db()
            return Response(LessonRecordingSerializer(recording).data, status=502)
        return Response(LessonRecordingSerializer(recording).data)


def _mark_stop_failure(recording_id):
    LessonRecording.objects.filter(pk=recording_id, status=LessonRecording.Status.PROCESSING).update(
        status=LessonRecording.Status.FAILED, error='LiveKit не подтвердил остановку Egress.',
    )


def _ensure_recording(session_id):
    with transaction.atomic():
        session = LiveSession.objects.select_for_update().get(pk=session_id)
        if not session.recording_enabled or session.status != LiveSession.Status.ACTIVE:
            return None
        if not session.participants.filter(
            user_id=session.teacher_id, recording_consent_at__isnull=False,
            status=SessionParticipant.Status.PRESENT,
        ).exists():
            return None
        existing = session.recordings.order_by('-id').first()
        if existing:
            return existing
        key = f'session-{session.id}-{uuid4().hex}.mp4'
        recording = LessonRecording.objects.create(session=session, file_key=key)

    try:
        egress_id, _ = async_to_sync(start_room_recording)(session, key)
    except Exception:
        LessonRecording.objects.filter(pk=recording.pk, egress_id__isnull=True).update(
            status=LessonRecording.Status.FAILED, error='LiveKit не подтвердил запуск Egress.',
        )
    else:
        LessonRecording.objects.filter(pk=recording.pk, egress_id__isnull=True).update(egress_id=egress_id)
        stop_late_start = LessonRecording.objects.filter(
            pk=recording.pk, session__status=LiveSession.Status.ENDED,
            status__in=[LessonRecording.Status.PENDING, LessonRecording.Status.RECORDING],
        ).update(status=LessonRecording.Status.PROCESSING)
        if stop_late_start:
            try:
                async_to_sync(stop_room_recording)(egress_id)
            except Exception:
                _mark_stop_failure(recording.pk)
    recording.refresh_from_db()
    return recording


def _file_chunks(path, start, length, chunk_size=64 * 1024):
    with path.open('rb') as stream:
        stream.seek(start)
        remaining = length
        while remaining > 0:
            chunk = stream.read(min(chunk_size, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


async def _async_file_chunks(path, start, length):
    chunks = _file_chunks(path, start, length)
    try:
        while chunk := await asyncio.to_thread(next, chunks, None):
            yield chunk
    finally:
        await asyncio.to_thread(chunks.close)


def _playback_bounds(range_header, size):
    if not range_header:
        return 0, size - 1
    match = re.fullmatch(r'bytes=([0-9]{0,20})-([0-9]{0,20})', range_header.strip())
    if not match or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:
        start, end = max(0, size - int(last)), size - 1
    else:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
    if start > end or start >= size:
        return None
    return start, end


class RecordingPlaybackView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, recording_id):
        recording = get_object_or_404(
            LessonRecording.objects.select_related(
                'session__lesson__module__course', 'session__group__course', 'session__teacher'
            ),
            id=recording_id,
            status=LessonRecording.Status.READY,
        )
        if not can_access_session(request.user, recording.session):
            return Response(status=404)
        file_info = _recording_file(recording.file_key, recording.size_bytes)
        if not file_info:
            return Response({'detail': 'Файл записи недоступен.'}, status=404)
        path, size = file_info
        range_header = request.headers.get('Range')
        bounds = _playback_bounds(range_header, size)
        if bounds is None:
            return Response(status=416, headers={'Content-Range': f'bytes */{size}'})
        start, end = bounds
        response_status = 206 if range_header else 200
        length = end - start + 1
        chunk_source = _async_file_chunks if isinstance(request._request, ASGIRequest) else _file_chunks
        response = StreamingHttpResponse(
            chunk_source(path, start, length),
            status=response_status,
            content_type='video/mp4',
        )
        response['Accept-Ranges'] = 'bytes'
        response['Content-Length'] = str(length)
        response['Content-Disposition'] = 'inline; filename="lesson-recording.mp4"'
        response['Cache-Control'] = 'private, no-store'
        if response_status == 206:
            response['Content-Range'] = f'bytes {start}-{end}/{size}'
        return response


def _recording_file(file_key, expected_size=None):
    if not file_key:
        return None
    try:
        root = Path(settings.RECORDINGS_ROOT).resolve()
        path = (root / file_key).resolve()
        if path.is_relative_to(root) and path.is_file():
            size = path.stat().st_size
            if size and (not expected_size or size == expected_size):
                return path, size
    except (OSError, ValueError, RuntimeError) as exc:
        logger.warning('Could not inspect lesson recording metadata (%s)', type(exc).__name__)
    return None


def _complete_mp4(path, size):
    required = {b'ftyp', b'moov', b'mdat'}
    offset = 0
    try:
        with path.open('rb') as stream:
            while offset < size:
                stream.seek(offset)
                header = stream.read(8)
                if len(header) != 8:
                    return False
                box_size = int.from_bytes(header[:4], 'big')
                header_size = 8
                if box_size == 1:
                    extended = stream.read(8)
                    if len(extended) != 8:
                        return False
                    box_size = int.from_bytes(extended, 'big')
                    header_size = 16
                elif box_size == 0:
                    box_size = size - offset
                if box_size < header_size or offset + box_size > size:
                    return False
                if box_size > header_size:
                    required.discard(header[4:])
                offset += box_size
    except OSError:
        return False
    return not required


def _finish_recording(recording, info):
    file_info = _recording_file(recording.file_key)
    outputs = info.file_results or ([info.file] if info.HasField('file') else [])
    output = next((item for item in outputs if PurePosixPath(item.filename).name == recording.file_key), None)
    if not file_info:
        recording.status = LessonRecording.Status.FAILED
        recording.error = 'Egress завершён, но итоговый файл не найден или пуст.'
    elif outputs and (output is None or output.size != file_info[1] or not _complete_mp4(*file_info)):
        recording.status = LessonRecording.Status.FAILED
        recording.error = 'Итоговый MP4 повреждён или отличается от результата Egress.'
    else:
        recording.status = LessonRecording.Status.READY
        recording.size_bytes = file_info[1]
        recording.duration_seconds = max(0, info.ended_at - info.started_at) // 1_000_000_000
        recording.error = ''


def _update_recording(recording, info):
    if recording.status == LessonRecording.Status.READY:
        return
    previous = recording.status
    recording.egress_id = info.egress_id
    if info.status == api.EgressStatus.EGRESS_COMPLETE:
        _finish_recording(recording, info)
    elif info.status in (
        api.EgressStatus.EGRESS_FAILED, api.EgressStatus.EGRESS_ABORTED, api.EgressStatus.EGRESS_LIMIT_REACHED,
    ):
        recording.status = LessonRecording.Status.FAILED
        recording.error = 'Egress не завершил запись.'
    elif info.status == api.EgressStatus.EGRESS_ENDING and previous != LessonRecording.Status.FAILED:
        recording.status = LessonRecording.Status.PROCESSING
    elif info.status == api.EgressStatus.EGRESS_ACTIVE and previous == LessonRecording.Status.PENDING:
        recording.status = LessonRecording.Status.RECORDING
    recording.save()
    if recording.status != previous:
        AuditLog.objects.create(
            action=AuditLog.Action.RECORDING_CHANGED,
            target_type='LessonRecording', target_id=recording.pk,
            details={'status': recording.status},
        )


def _signal_token(request):
    from urllib.parse import parse_qs

    raw_query = request.headers.get('X-KnewIT-Signal-Query', '')
    if len(raw_query) > 8192:
        return None, 400
    try:
        tokens = parse_qs(raw_query, max_num_fields=32).get('access_token', [])
    except ValueError:
        return None, 400
    authorization = request.headers.get('Authorization', '')
    if authorization:
        scheme, _, bearer = authorization.partition(' ')
        if scheme.lower() != 'bearer' or not bearer:
            return None, 401
        if not tokens or bearer not in tokens:
            tokens.append(bearer)
    if len(tokens) != 1 or len(tokens[0]) > 4096:
        return None, 401
    return tokens[0], None


def _has_recording_consent(session, user):
    return not session.recording_enabled or session.participants.filter(
        user=user, recording_consent_at__isnull=False,
    ).exists()


class LiveKitAdmissionView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        token, error = _signal_token(request)
        if error:
            return Response(status=error)
        try:
            claims = api.TokenVerifier(settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET).verify(token)
        except Exception:
            return Response(status=401)
        identity = claims.identity
        grant = claims.video
        if not grant or not grant.room_join or not identity.isascii() or not identity.isdecimal() or len(identity) > 18:
            return Response(status=403)
        session = LiveSession.objects.select_related('lesson__module', 'group__course').filter(
            room_name=grant.room, status=LiveSession.Status.ACTIVE,
            group__is_active=True, group__course__is_active=True,
        ).first()
        user = get_user_model().objects.filter(pk=int(identity)).first()
        if not session or not user or not can_access_session(user, session):
            return Response(status=403)
        if not _has_recording_consent(session, user):
            return Response(status=403)
        return Response(status=204)


def _reject_invalid_join(event):
    if event.event != 'participant_joined' or not event.participant.identity.isdecimal():
        return None

    candidate = LiveSession.objects.select_related(
        'lesson__module', 'group__course',
    ).filter(room_name=event.room.name).first()
    identity = event.participant.identity
    user = get_user_model().objects.filter(pk=int(identity)).first() if len(identity) <= 18 else None
    if candidate and (
        candidate.status != LiveSession.Status.ACTIVE
        or not user or not user.is_active or not can_access_session(user, candidate)
        or not _has_recording_consent(candidate, user)
    ):
        result = disconnect_media(candidate.room_name, identity)
        return Response(status=503 if result == 'failed' else 200)
    return None


def _apply_participant_event(event, session):
    auto_record = False
    identity = getattr(event.participant, 'identity', '')
    if identity.isascii() and identity.isdecimal() and len(identity) <= 18 and event.event in {
        'participant_joined', 'participant_left',
    }:
        participant, _ = SessionParticipant.objects.select_for_update().get_or_create(
            session=session,
            user_id=int(identity),
        )
        now = timezone.now()
        if event.event == 'participant_joined':
            participant.first_joined_at = participant.first_joined_at or now
            participant.last_joined_at = now
            participant.left_at = None
            participant.status = SessionParticipant.Status.PRESENT
            auto_record = session.recording_enabled and participant.user_id == session.teacher_id
        else:
            participant.left_at = now
            participant.status = SessionParticipant.Status.LEFT
        participant.save()
        AuditLog.objects.create(
            actor=None, action=AuditLog.Action.PARTICIPANT_CHANGED,
            target_type='SessionParticipant', target_id=participant.id,
            details={'status': participant.status},
        )
    return auto_record


def _apply_egress_event(event, session, egress_info):
    if egress_info and event.event in {'egress_started', 'egress_updated', 'egress_ended'}:
        recording = LessonRecording.objects.select_for_update().filter(
            session=session,
            egress_id=egress_info.egress_id,
        ).first()
        if recording is None:
            file_output = egress_info.room_composite.file_outputs
            if file_output:
                recording = session.recordings.select_for_update().filter(
                    file_key=Path(file_output[0].filepath).name, egress_id__isnull=True,
                ).first()
                if recording:
                    recording.egress_id = egress_info.egress_id
        if recording is not None:
            _update_recording(recording, egress_info)


class LiveKitWebhookView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        if not settings.LIVEKIT_API_KEY or not settings.LIVEKIT_API_SECRET:
            return Response(status=503)
        try:
            receiver = api.WebhookReceiver(api.TokenVerifier(settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET))
            event = receiver.receive(request.body.decode('utf-8'), request.headers.get('Authorization', ''))
        except Exception:
            return Response({'detail': 'Недействительная подпись webhook.'}, status=401)

        rejected = _reject_invalid_join(event)
        if rejected is not None:
            return rejected

        event_id = event.id or f'{event.event}:{event.created_at}'
        try:
            with transaction.atomic():
                LiveKitEvent.objects.create(event_id=event_id, event_type=event.event)
                egress_info = getattr(event, 'egress_info', None)
                room_name = getattr(event.room, 'name', '') or getattr(egress_info, 'room_name', '')
                session = LiveSession.objects.select_for_update().get(room_name=room_name)
                auto_record = _apply_participant_event(event, session)
                _apply_egress_event(event, session, egress_info)
        except LiveSession.DoesNotExist:
            return Response({'detail': 'Неизвестная комната.'}, status=404)
        except IntegrityError:
            return Response({'duplicate': True}, status=200)
        if auto_record:
            _ensure_recording(session.pk)
        return Response({'ok': True})
