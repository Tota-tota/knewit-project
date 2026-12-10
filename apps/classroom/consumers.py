import json
import time
from collections import deque

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.db import transaction
from django.contrib.auth import get_user_model

from .models import LessonNotes, LiveSession
from .services import can_access_session
from .views import _valid_notes_document


class LessonNotesConsumer(AsyncJsonWebsocketConsumer):
    max_messages = 20
    rate_window_seconds = 10

    async def connect(self):
        user = self.scope['user']
        if not user.is_authenticated:
            await self.close(code=4401)
            return
        self.session_id = self.scope['url_route']['kwargs']['session_id']
        access = await self._access(user.id)
        if access is None:
            await self.close(code=4404)
            return
        self.can_edit = access['can_edit']
        self.room_group_name = f'classroom_notes_{self.session_id}'
        self.access_group_name = f"classroom_access_{access['group_id']}_{user.id}"
        self.message_times = deque()
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.channel_layer.group_add(self.access_group_name, self.channel_name)
        if await self._access(user.id) is None:
            await self.close(code=4404)
            return
        await self.accept()
        notes = await self._get_notes(access['teacher_id'])
        await self.send_json({'type': 'notes.snapshot', **notes, 'can_edit': self.can_edit})

    async def disconnect(self, close_code):
        if hasattr(self, 'room_group_name'):
            await self.channel_layer.group_discard(self.room_group_name, self.channel_name)
            await self.channel_layer.group_discard(self.access_group_name, self.channel_name)

    async def access_revoked(self, event):
        if await self._access(self.scope['user'].id) is None:
            await self.close(code=4403)

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        if bytes_data is not None or text_data is None or len(text_data.encode('utf-8')) > 200_000:
            await self.close(code=4400)
            return
        now = time.monotonic()
        while self.message_times and now - self.message_times[0] > self.rate_window_seconds:
            self.message_times.popleft()
        if len(self.message_times) >= self.max_messages:
            await self.send_json({'type': 'notes.error', 'detail': 'Слишком много сообщений.'})
            return
        self.message_times.append(now)
        try:
            content = json.loads(text_data)
        except (json.JSONDecodeError, RecursionError):
            await self.send_json({'type': 'notes.error', 'detail': 'Некорректный JSON.'})
            return
        await self.receive_json(content)

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict) or content.get('type') != 'notes.save':
            await self.send_json({'type': 'notes.error', 'detail': 'Неизвестный тип сообщения.'})
            return
        if not self.can_edit:
            await self.send_json({'type': 'notes.error', 'detail': 'Редактирование запрещено.'})
            return
        document = content.get('content')
        version = content.get('version')
        if type(version) is not int or version < 0 or not _valid_notes_document(document):
            await self.send_json({'type': 'notes.error', 'detail': 'Недопустимый документ или версия.'})
            return
        result = await self._save_notes(self.scope['user'].id, document, version)
        if result is None:
            await self.send_json({'type': 'notes.error', 'detail': 'Заметки доступны только для чтения.'})
            return
        if result['conflict']:
            await self.send_json({'type': 'notes.conflict', **result['notes']})
            return
        await self.send_json({'type': 'notes.saved', **result['notes']})
        await self.channel_layer.group_send(
            self.room_group_name,
            {'type': 'notes.update', 'sender': self.channel_name, **result['notes']},
        )

    async def notes_update(self, event):
        if event['sender'] == self.channel_name:
            return
        if await self._access(self.scope['user'].id) is None:
            await self.close(code=4403)
            return
        await self.send_json({
            'type': 'notes.updated',
            'content': event['content'],
            'version': event['version'],
            'saved_at': event['saved_at'],
        })

    @database_sync_to_async
    def _access(self, user_id):
        session = LiveSession.objects.select_related(
            'lesson__module__course', 'group__course', 'teacher'
        ).filter(id=self.session_id).first()
        user = get_user_model().objects.filter(pk=user_id).first()
        if session is None or user is None or not can_access_session(user, session):
            return None
        return {
            'teacher_id': session.teacher_id,
            'group_id': session.group_id,
            'can_edit': user.role == 'teacher' and session.status != LiveSession.Status.ENDED,
        }

    @database_sync_to_async
    def _get_notes(self, teacher_id):
        notes, _ = LessonNotes.objects.get_or_create(
            session_id=self.session_id,
            defaults={'author_id': teacher_id},
        )
        return {'content': notes.content, 'version': notes.version, 'saved_at': notes.saved_at.isoformat()}

    @database_sync_to_async
    def _save_notes(self, author_id, content, expected_version):
        with transaction.atomic():
            session = LiveSession.objects.select_for_update().filter(
                id=self.session_id, teacher_id=author_id, teacher__role='teacher', teacher__is_active=True,
            ).exclude(status=LiveSession.Status.ENDED).first()
            if session is None or not can_access_session(session.teacher, session):
                return None
            notes, _ = LessonNotes.objects.select_for_update().get_or_create(
                session=session,
                defaults={'author_id': author_id},
            )
            if notes.version != expected_version:
                return {'conflict': True, 'notes': {
                    'content': notes.content, 'version': notes.version, 'saved_at': notes.saved_at.isoformat(),
                }}
            notes.content = content
            notes.version += 1
            notes.author_id = author_id
            notes.save(update_fields=['content', 'version', 'author', 'saved_at'])
            return {'conflict': False, 'notes': {
                'content': notes.content, 'version': notes.version, 'saved_at': notes.saved_at.isoformat(),
            }}
