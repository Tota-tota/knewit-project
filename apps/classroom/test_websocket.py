from asgiref.sync import async_to_sync
from channels.routing import URLRouter
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, override_settings
from django.urls import path

from apps.courses.models import Course
from apps.groups.models import Enrollment, Group
from apps.materials.models import Lesson, Module

from .consumers import LessonNotesConsumer
from .models import LiveSession


User = get_user_model()
CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}


def application_for(user):
    router = URLRouter([path('ws/classroom/<int:session_id>/notes/', LessonNotesConsumer.as_asgi())])

    async def application(scope, receive, send):
        scope['user'] = user
        await router(scope, receive, send)

    return application


@override_settings(CHANNEL_LAYERS=CHANNEL_LAYERS)
class LessonNotesWebSocketTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.teacher = User.objects.create_user(username='ws-teacher', password='x', role='teacher')
        self.student = User.objects.create_user(username='ws-student', password='x', role='student')
        self.outsider = User.objects.create_user(username='ws-outsider', password='x', role='student')
        course = Course.objects.create(title='WS', teacher=self.teacher)
        group = Group.objects.create(name='WS-1', course=course)
        Enrollment.objects.create(group=group, student=self.student)
        module = Module.objects.create(title='WS', course=course, is_published=True)
        lesson = Lesson.objects.create(title='WS', module=module, is_published=True)
        self.session = LiveSession.objects.create(lesson=lesson, group=group, teacher=self.teacher)

    def test_teacher_saves_and_student_is_read_only(self):
        async_to_sync(self._teacher_student_scenario)()

    async def _teacher_student_scenario(self):
        url = f'/ws/classroom/{self.session.id}/notes/'
        teacher = WebsocketCommunicator(application_for(self.teacher), url)
        student = WebsocketCommunicator(application_for(self.student), url)
        self.assertTrue((await teacher.connect())[0])
        self.assertTrue((await student.connect())[0])
        self.assertEqual((await teacher.receive_json_from())['type'], 'notes.snapshot')
        self.assertFalse((await student.receive_json_from())['can_edit'])
        document = {'type': 'doc', 'content': [{'type': 'paragraph'}]}
        await teacher.send_json_to({'type': 'notes.save', 'content': document, 'version': 0})
        self.assertEqual((await teacher.receive_json_from())['type'], 'notes.saved')
        update = await student.receive_json_from()
        self.assertEqual((update['type'], update['version']), ('notes.updated', 1))
        await student.send_json_to({'type': 'notes.save', 'content': document, 'version': 1})
        self.assertEqual((await student.receive_json_from())['type'], 'notes.error')
        await teacher.disconnect()
        await student.disconnect()

    def test_outsider_is_rejected(self):
        async_to_sync(self._outsider_scenario)()

    async def _outsider_scenario(self):
        communicator = WebsocketCommunicator(
            application_for(self.outsider),
            f'/ws/classroom/{self.session.id}/notes/',
        )
        connected, close_code = await communicator.connect()
        self.assertFalse(connected)
        self.assertEqual(close_code, 4404)

    def test_second_teacher_tab_receives_update_and_stale_write_conflicts(self):
        async_to_sync(self._second_tab_scenario)()

    async def _second_tab_scenario(self):
        url = f'/ws/classroom/{self.session.id}/notes/'
        first = WebsocketCommunicator(application_for(self.teacher), url)
        second = WebsocketCommunicator(application_for(self.teacher), url)
        for tab in (first, second):
            self.assertTrue((await tab.connect())[0])
            await tab.receive_json_from()
        doc = {'type': 'doc', 'content': [{'type': 'paragraph'}]}
        request = {'type': 'notes.save', 'version': 0, 'content': doc}
        await first.send_json_to(request)
        self.assertEqual((await first.receive_json_from())['type'], 'notes.saved')
        self.assertEqual((await second.receive_json_from())['type'], 'notes.updated')
        await second.send_json_to(request)
        self.assertEqual((await second.receive_json_from())['type'], 'notes.conflict')
        await first.disconnect()
        await second.disconnect()

    def test_deactivation_closes_open_socket_and_rejects_reconnect(self):
        async_to_sync(self._deactivation_scenario)()

    async def _deactivation_scenario(self):
        url = f'/ws/classroom/{self.session.id}/notes/'
        student = WebsocketCommunicator(application_for(self.student), url)
        self.assertTrue((await student.connect())[0])
        await student.receive_json_from()
        await self._deactivate()
        self.assertEqual((await student.receive_output())['code'], 4403)
        await student.disconnect()
        reconnect = WebsocketCommunicator(application_for(self.student), url)
        self.assertEqual(await reconnect.connect(), (False, 4404))

    @database_sync_to_async
    def _deactivate(self):
        enrollment = Enrollment.objects.get(group_id=self.session.group_id, student=self.student)
        enrollment.is_active = False
        enrollment.save(update_fields=['is_active'])
