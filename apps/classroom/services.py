import asyncio
from datetime import timedelta
import logging

from aiohttp import ClientTimeout
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from livekit import api

from apps.groups.models import Enrollment
from apps.audit.models import AuditLog

from .models import LiveSession

logger = logging.getLogger(__name__)


def livekit_client(timeout=5):
    return api.LiveKitAPI(
        settings.LIVEKIT_INTERNAL_URL, settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET,
        timeout=ClientTimeout(total=timeout),
    )


async def remove_participant(room, identity):
    async with livekit_client() as client:
        try:
            await client.room.remove_participant(api.RoomParticipantIdentity(room=room, identity=str(identity)))
        except api.TwirpError as exc:
            if exc.code != 'not_found':
                raise


def disconnect_media(room, identity):
    if not (settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET):
        return 'not_configured'
    try:
        async_to_sync(remove_participant)(room, identity)
    except Exception:
        logger.warning('LiveKit participant removal failed')
        return 'failed'
    return 'removed_or_absent'


def revoke_enrollment_access(enrollment_id, using):
    enrollment = Enrollment.objects.using(using).filter(pk=enrollment_id, is_active=False).first()
    if enrollment is None:
        return
    try:
        async_to_sync(get_channel_layer().group_send)(
            f'classroom_access_{enrollment.group_id}_{enrollment.student_id}',
            {'type': 'access.revoked'},
        )
    except Exception:
        logger.warning('Classroom access notification failed')
    session = LiveSession.objects.using(using).filter(
        group_id=enrollment.group_id, status=LiveSession.Status.ACTIVE,
    ).first()
    if session:
        result = disconnect_media(session.room_name, enrollment.student_id)
        AuditLog.objects.using(using).create(
            action=AuditLog.Action.PARTICIPANT_CHANGED,
            target_type='Enrollment', target_id=enrollment_id,
            details={'action': 'access_revoked', 'media': result},
        )

def can_access_session(user, session):
    if not user.is_active or session.lesson.module.course_id != session.group.course_id:
        return False
    if session.group.course.teacher_id != session.teacher_id:
        return False
    if user.role == 'teacher':
        return session.teacher_id == user.id
    if user.role != 'student':
        return False
    if not session.group.is_active or not session.group.course.is_active:
        return False
    if not session.lesson.is_published or not session.lesson.module.is_published:
        return False
    return Enrollment.objects.filter(group=session.group, student=user, is_active=True).exists()


def sessions_for_user(user):
    queryset = LiveSession.objects.select_related('lesson__module__course', 'group__course', 'teacher')
    if user.role == 'teacher':
        return queryset.filter(teacher=user)
    if user.role == 'student':
        return queryset.filter(
            group__enrollments__student=user,
            group__enrollments__is_active=True,
            group__is_active=True,
            group__course__is_active=True,
            lesson__is_published=True,
            lesson__module__is_published=True,
            group__course_id=models.F('lesson__module__course_id'),
            teacher_id=models.F('group__course__teacher_id'),
        ).distinct()
    return queryset.none()


def issue_livekit_token(user, session):
    api_key = settings.LIVEKIT_API_KEY
    api_secret = settings.LIVEKIT_API_SECRET
    if not api_key or not api_secret:
        raise ImproperlyConfigured('LIVEKIT_API_KEY и LIVEKIT_API_SECRET не настроены.')
    sources = ['microphone']
    if user.role == 'teacher':
        sources += ['screen_share', 'screen_share_audio']
    grants = api.VideoGrants(
        room_join=True,
        room=session.room_name,
        can_publish=True,
        can_subscribe=True,
        can_publish_data=False,
        can_publish_sources=sources,
    )
    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity(str(user.pk))
        .with_name(user.get_full_name() or user.username)
        .with_grants(grants)
        .with_ttl(timedelta(minutes=2))
    )
    return token.to_jwt()


async def ensure_livekit_room(room_name):
    async with livekit_client(timeout=3) as client:
        # Bound the full RPC even when the SDK overrides the session timeout.
        await asyncio.wait_for(
            client.room.create_room(api.CreateRoomRequest(
                name=room_name, empty_timeout=300, departure_timeout=120,
            )),
            timeout=3,
        )


async def start_room_recording(session, file_key):
    client = livekit_client(timeout=20)
    request = api.RoomCompositeEgressRequest(
        room_name=session.room_name,
        layout='speaker-light',
        preset=api.EncodingOptionsPreset.H264_720P_30,
        file_outputs=[api.EncodedFileOutput(
            file_type=api.EncodedFileType.MP4,
            filepath=f'/recordings/{file_key}',
        )],
    )
    try:
        info = await client.egress.start_room_composite_egress(request)
        return info.egress_id, file_key
    finally:
        await client.aclose()


async def stop_room_recording(egress_id):
    client = livekit_client()
    try:
        return await client.egress.stop_egress(api.StopEgressRequest(egress_id=egress_id))
    finally:
        await client.aclose()


async def list_room_recordings(room_name):
    async with livekit_client() as client:
        cursor = None
        while True:
            response = await client.egress.list_egress(api.ListEgressRequest(
                room_name=room_name, page_token=cursor,
            ))
            for item in response.items:
                yield item
            cursor = response.next_page_token
            if not cursor:
                break


async def mute_participant_track(session, participant_identity, track_sid):
    client = livekit_client()
    try:
        return await client.room.mute_published_track(api.MuteRoomTrackRequest(
            room=session.room_name,
            identity=str(participant_identity),
            track_sid=track_sid,
            muted=True,
        ))
    finally:
        await client.aclose()


async def close_livekit_room(session):
    client = livekit_client()
    try:
        try:
            return await client.room.delete_room(api.DeleteRoomRequest(room=session.room_name))
        except api.TwirpError as exc:
            if exc.code != 'not_found':
                raise
    finally:
        await client.aclose()
