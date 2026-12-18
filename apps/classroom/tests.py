from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase
from livekit import api

from apps.groups.models import Enrollment, Group
from apps.assignments.models import Assignment, Submission
from apps.materials.models import Lesson, Module
from apps.courses.models import Course

from .models import LessonNotes, LessonRecording, LiveKitEvent, LiveSession, SessionParticipant
from .views import _update_recording


User = get_user_model()
DOC = {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': 'Текст'}]}]}


async def async_success(*args, **kwargs):
    return None


class ClassroomAPITests(APITestCase):
    def setUp(self):
        self.provisioning = patch('apps.classroom.views.ensure_livekit_room', new_callable=AsyncMock)
        self.room = self.provisioning.start()
        self.addCleanup(self.provisioning.stop)

    @override_settings(LIVEKIT_API_KEY='devkey', LIVEKIT_API_SECRET='test-only-not-a-real-secret-value')
    def test_signaling_admission_checks_current_membership_consent_and_room(self):
        from .services import issue_livekit_token

        session = self.create_session(status=LiveSession.Status.ACTIVE, recording_enabled=True)
        url = reverse('classroom:livekit-admission')
        valid = issue_livekit_token(self.student, session)
        other = issue_livekit_token(self.other_student, session)
        query = f'access_token={valid}'
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url, HTTP_X_KNEWIT_SIGNAL_QUERY=query).status_code, 403)
        SessionParticipant.objects.create(session=session, user=self.student, recording_consent_at=session.created_at)
        self.assertEqual(self.client.get(url, HTTP_X_KNEWIT_SIGNAL_QUERY=query).status_code, 204)
        self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION=f'Bearer {valid}').status_code, 204)
        self.assertEqual(self.client.get(
            url, HTTP_X_KNEWIT_SIGNAL_QUERY=query, HTTP_AUTHORIZATION=f'Bearer {other}',
        ).status_code, 401)
        Enrollment.objects.filter(group=self.group, student=self.student).update(is_active=False)
        self.assertEqual(self.client.get(url, HTTP_X_KNEWIT_SIGNAL_QUERY=query).status_code, 403)
        Enrollment.objects.filter(group=self.group, student=self.student).update(is_active=True)
        session.status = LiveSession.Status.ENDED
        session.save(update_fields=['status'])
        self.assertEqual(self.client.get(url, HTTP_X_KNEWIT_SIGNAL_QUERY=query).status_code, 403)

    @override_settings(LIVEKIT_API_KEY='devkey', LIVEKIT_API_SECRET='test-only-not-a-real-secret-value')
    def test_provisioning_failure_returns_no_token_and_ended_room_is_never_provisioned(self):
        session = self.create_session(status=LiveSession.Status.ACTIVE)
        self.client.force_authenticate(self.student)
        self.room.side_effect = RuntimeError('media unavailable')
        url = reverse('classroom:session-token', args=[session.pk])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('token', response.data)
        self.room.assert_awaited_once_with(session.room_name)
        session.status = LiveSession.Status.ENDED
        session.save(update_fields=['status'])
        self.assertEqual(self.client.post(url).status_code, 409)
        self.room.assert_awaited_once()

    def test_server_rendered_pilot_flow_from_login_to_second_submission(self):
        self.assertRedirects(self.client.post(reverse('login'), {
            'username': self.teacher.username, 'password': 'x',
        }), reverse('teacher_dashboard'))
        teacher_home = reverse('teacher_dashboard')
        self.assertContains(self.client.get(teacher_home, {'course': self.course.pk}), self.group.name)
        self.assertContains(self.client.get(teacher_home, {'group': self.group.pk}), self.lesson.title)
        lesson_page = self.client.get(teacher_home, {'lesson': self.lesson.pk})
        schedule = reverse('classroom-schedule', args=[self.lesson.pk])
        self.assertContains(lesson_page, schedule)
        classroom = self.client.post(schedule, {'group': self.group.pk}, follow=True)
        self.assertContains(classroom, 'Начать занятие с записью')
        session = LiveSession.objects.get(lesson=self.lesson, group=self.group)
        self.assertEqual(self.client.post(reverse('classroom:session-start', args=[session.pk]),
                                         {'recording': True}, format='json').status_code, 200)
        self.assertEqual(self.client.put(reverse('classroom:session-notes', args=[session.pk]),
                                        {'content': DOC, 'version': 0}, format='json').status_code, 200)
        self.assertEqual(self.client.post(reverse('classroom:session-end', args=[session.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse('create_task'), {
            'task_name': 'Pilot assignment', 'group': self.group.pk,
            'deadline': '2030-01-01T10:00',
        }).status_code, 302)
        assignment = Assignment.objects.get(task_name='Pilot assignment')
        self.client.force_login(self.student)
        student_home = reverse('student_dashboard')
        self.assertContains(self.client.get(student_home), classroom.redirect_chain[-1][0])
        notes = self.client.get(reverse('classroom:session-notes', args=[session.pk]))
        self.assertEqual(notes.data['content'], DOC)
        submit = reverse('submit_task', args=[assignment.pk])
        self.assertContains(self.client.get(student_home), submit)
        self.assertEqual(self.client.post(submit, {'description': 'First attempt'}).status_code, 302)
        attempt = Submission.objects.get(assignment=assignment)
        self.client.force_login(self.teacher)
        review = reverse('review_submission', args=[attempt.pk])
        self.assertContains(self.client.get(teacher_home), review)
        self.assertEqual(self.client.post(review, {
            'status': Submission.Status.NEEDS_REVISION, 'teacher_comment': 'Add an example',
        }).status_code, 302)
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(submit, {'description': 'Second attempt'}).status_code, 302)
        history = self.client.get(reverse('my_submission', args=[assignment.pk]))
        self.assertContains(history, 'Add an example')
        self.assertContains(history, 'Second attempt')
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get(submit).status_code, 404)

    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(username='host', password='x', role='teacher')
        cls.other_teacher = User.objects.create_user(username='other-host', password='x', role='teacher')
        cls.student = User.objects.create_user(username='learner', password='x', role='student')
        cls.other_student = User.objects.create_user(username='other-learner', password='x', role='student')
        cls.course = Course.objects.create(title='Python', teacher=cls.teacher)
        cls.other_course = Course.objects.create(title='SQL', teacher=cls.other_teacher)
        cls.group = Group.objects.create(name='P1', course=cls.course)
        cls.other_group = Group.objects.create(name='S1', course=cls.other_course)
        Enrollment.objects.create(group=cls.group, student=cls.student)
        Enrollment.objects.create(group=cls.other_group, student=cls.other_student)
        cls.module = Module.objects.create(title='Основы', course=cls.course, is_published=True)
        cls.lesson = Lesson.objects.create(title='Урок', module=cls.module, is_published=True)
        cls.other_module = Module.objects.create(title='SQL', course=cls.other_course, is_published=True)
        cls.other_lesson = Lesson.objects.create(title='SQL урок', module=cls.other_module, is_published=True)

    def create_session(self, **kwargs):
        defaults = {'lesson': self.lesson, 'group': self.group, 'teacher': self.teacher}
        defaults.update(kwargs)
        return LiveSession.objects.create(**defaults)

    def test_manager_filters_real_sessions_and_shows_recording_status(self):
        manager = User.objects.create_user(username='manager', role='manager')
        self.client.force_login(manager)
        now = timezone.now()
        session = self.create_session(status=LiveSession.Status.ENDED, started_at=now, ended_at=now)
        LessonRecording.objects.create(session=session, status=LessonRecording.Status.READY)
        other = self.create_session(
            lesson=self.other_lesson, group=self.other_group, teacher=self.other_teacher,
            status=LiveSession.Status.ENDED, started_at=now, ended_at=now,
        )
        url = reverse('manager_dashboard')
        row = f'data-session-id="{session.pk}"'
        other_row = f'data-session-id="{other.pk}"'
        self.assertContains(self.client.get(url), other_row)
        response = self.client.get(url, {
            'week': timezone.localdate(now).isoformat(),
            'teacher': self.teacher.pk,
            'group': self.group.pk,
        })
        self.assertContains(response, row)
        self.assertContains(response, 'Готово')
        self.assertNotContains(response, other_row)
        self.assertNotContains(self.client.get(url, {'week': '2020-01-01'}), row)
        self.assertEqual(self.client.get(url, {'teacher': 'invalid'}).status_code, 400)

    def test_teacher_creates_session_for_own_group(self):
        self.client.force_authenticate(self.teacher)
        response = self.client.post(reverse('classroom:session-list'), {
            'lesson': self.lesson.id,
            'group': self.group.id,
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(LiveSession.objects.get().teacher, self.teacher)

    def test_teacher_cannot_create_for_foreign_or_mismatched_group(self):
        self.client.force_authenticate(self.teacher)
        for lesson, group in [
            (self.other_lesson, self.other_group),
            (self.lesson, self.other_group),
        ]:
            response = self.client.post(reverse('classroom:session-list'), {
                'lesson': lesson.id,
                'group': group.id,
            })
            self.assertEqual(response.status_code, 400)
        self.assertFalse(LiveSession.objects.exists())

    def test_start_and_end_are_idempotent(self):
        session = self.create_session()
        self.client.force_authenticate(self.teacher)
        start_url = reverse('classroom:session-start', args=[session.id])
        end_url = reverse('classroom:session-end', args=[session.id])
        first_start = self.client.post(start_url)
        second_start = self.client.post(start_url)
        self.assertEqual((first_start.status_code, second_start.status_code), (200, 200))
        started_at = LiveSession.objects.get(id=session.id).started_at
        self.client.post(end_url)
        second_end = self.client.post(end_url)
        session.refresh_from_db()
        self.assertEqual(second_end.status_code, 200)
        self.assertEqual(session.started_at, started_at)
        self.assertEqual(session.status, LiveSession.Status.ENDED)

    @override_settings(LIVEKIT_API_KEY='devkey', LIVEKIT_API_SECRET='secretsecretsecretsecretsecretsecret')
    def test_enrolled_student_gets_room_limited_token(self):
        session = self.create_session(status=LiveSession.Status.ACTIVE)
        self.client.force_authenticate(self.student)
        response = self.client.post(reverse('classroom:session-token', args=[session.id]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['token'])
        self.assertEqual(response.data['room'], session.room_name)

    @override_settings(LIVEKIT_API_KEY='devkey', LIVEKIT_API_SECRET='secretsecretsecretsecretsecretsecret')
    def test_foreign_or_inactive_student_gets_no_token(self):
        session = self.create_session(status=LiveSession.Status.ACTIVE)
        self.client.force_authenticate(self.other_student)
        self.assertEqual(self.client.post(reverse('classroom:session-token', args=[session.id])).status_code, 404)
        enrollment = Enrollment.objects.get(group=self.group, student=self.student)
        enrollment.is_active = False
        enrollment.save(update_fields=['is_active'])
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.post(reverse('classroom:session-token', args=[session.id])).status_code, 404)

    @override_settings(LIVEKIT_API_KEY='devkey', LIVEKIT_API_SECRET='secretsecretsecretsecretsecretsecret')
    def test_ended_session_does_not_issue_token(self):
        session = self.create_session(status=LiveSession.Status.ENDED)
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.post(reverse('classroom:session-token', args=[session.id])).status_code, 409)

    def test_student_cannot_change_notes_and_foreign_group_cannot_read(self):
        session = self.create_session()
        url = reverse('classroom:session-notes', args=[session.id])
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.put(url, {'content': DOC, 'version': 0}, format='json').status_code, 403)
        self.client.force_authenticate(self.other_student)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_notes_versions_and_sessions_are_isolated(self):
        first = self.create_session()
        second = self.create_session()
        self.client.force_authenticate(self.teacher)
        first_url = reverse('classroom:session-notes', args=[first.id])
        second_url = reverse('classroom:session-notes', args=[second.id])
        saved = self.client.put(first_url, {'content': DOC, 'version': 0}, format='json')
        self.assertEqual(saved.status_code, 200)
        stale = self.client.put(first_url, {'content': {'type': 'doc', 'content': []}, 'version': 0}, format='json')
        self.assertEqual(stale.status_code, 409)
        self.client.put(second_url, {'content': {'type': 'doc', 'content': []}, 'version': 0}, format='json')
        self.assertNotEqual(LessonNotes.objects.get(session=first).content, LessonNotes.objects.get(session=second).content)

    def test_saved_notes_remain_available_after_end(self):
        session = self.create_session(status=LiveSession.Status.ENDED)
        LessonNotes.objects.create(session=session, author=self.teacher, content=DOC, version=1)
        self.client.force_authenticate(self.student)
        response = self.client.get(reverse('classroom:session-notes', args=[session.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['version'], 1)

    def _event(self, event_id='evt-1', event_type='participant_joined'):
        return SimpleNamespace(
            id=event_id,
            event=event_type,
            created_at=1,
            room=SimpleNamespace(name=self.session.room_name),
            participant=SimpleNamespace(identity=str(self.student.id)),
        )

    @override_settings(LIVEKIT_API_KEY='devkey', LIVEKIT_API_SECRET='secretsecretsecretsecretsecretsecret')
    def test_fake_webhook_is_rejected(self):
        response = self.client.post(
            reverse('classroom:livekit-webhook'),
            data='{}',
            content_type='application/json',
            HTTP_AUTHORIZATION='bad',
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(LIVEKIT_API_KEY='devkey', LIVEKIT_API_SECRET='secretsecretsecretsecretsecretsecret')
    def test_duplicate_webhook_does_not_duplicate_attendance(self):
        self.session = self.create_session(status=LiveSession.Status.ACTIVE)
        receiver = Mock()
        receiver.receive.return_value = self._event()
        with patch('apps.classroom.views.api.WebhookReceiver', return_value=receiver):
            first = self.client.post(reverse('classroom:livekit-webhook'), data='{}', content_type='application/json')
            second = self.client.post(reverse('classroom:livekit-webhook'), data='{}', content_type='application/json')
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(LiveKitEvent.objects.count(), 1)
        self.assertEqual(SessionParticipant.objects.count(), 1)

    @override_settings(LIVEKIT_API_KEY='devkey', LIVEKIT_API_SECRET='secretsecretsecretsecretsecretsecret')
    def test_reconnect_updates_same_participant(self):
        self.session = self.create_session(status=LiveSession.Status.ACTIVE)
        receiver = Mock()
        events = [
            self._event('evt-join-1', 'participant_joined'),
            self._event('evt-left', 'participant_left'),
            self._event('evt-join-2', 'participant_joined'),
        ]
        receiver.receive.side_effect = events
        with patch('apps.classroom.views.api.WebhookReceiver', return_value=receiver):
            for _ in events:
                self.client.post(reverse('classroom:livekit-webhook'), data='{}', content_type='application/json')
        participant = SessionParticipant.objects.get()
        self.assertEqual(SessionParticipant.objects.count(), 1)
        self.assertEqual(participant.status, SessionParticipant.Status.PRESENT)
        self.assertIsNone(participant.left_at)

    def test_recording_is_unavailable_before_ready(self):
        session = self.create_session(status=LiveSession.Status.ENDED)
        recording = LessonRecording.objects.create(session=session, status=LessonRecording.Status.PROCESSING)
        self.client.force_authenticate(self.student)
        response = self.client.get(reverse('classroom:recording-playback', args=[recording.id]))
        self.assertEqual(response.status_code, 404)

    def test_foreign_group_cannot_play_ready_recording(self):
        session = self.create_session(status=LiveSession.Status.ENDED)
        recording = LessonRecording.objects.create(
            session=session, status=LessonRecording.Status.READY, file_key='video.mp4'
        )
        with TemporaryDirectory() as directory, self.settings(RECORDINGS_ROOT=Path(directory)):
            Path(directory, 'video.mp4').write_bytes(b'video')
            self.client.force_authenticate(self.other_student)
            response = self.client.get(reverse('classroom:recording-playback', args=[recording.id]))
        self.assertEqual(response.status_code, 404)

    def test_range_playback_and_path_traversal_protection(self):
        session = self.create_session(status=LiveSession.Status.ENDED)
        recording = LessonRecording.objects.create(
            session=session, status=LessonRecording.Status.READY, file_key='session/video.mp4'
        )
        with TemporaryDirectory() as directory, self.settings(RECORDINGS_ROOT=Path(directory)):
            path = Path(directory, 'session', 'video.mp4')
            path.parent.mkdir()
            path.write_bytes(b'0123456789')
            self.client.force_authenticate(self.student)
            response = self.client.get(
                reverse('classroom:recording-playback', args=[recording.id]),
                HTTP_RANGE='bytes=2-5',
            )
            body = b''.join(response.streaming_content)
            self.assertEqual((response.status_code, response['Content-Range'], body), (206, 'bytes 2-5/10', b'2345'))

            recording.file_key = '../outside.mp4'
            recording.save(update_fields=['file_key'])
            self.assertEqual(
                self.client.get(reverse('classroom:recording-playback', args=[recording.id])).status_code,
                404,
            )

    @override_settings(LIVEKIT_API_KEY='devkey', LIVEKIT_API_SECRET='secretsecretsecretsecretsecretsecret')
    @patch('apps.classroom.views.mute_participant_track', new=async_success)
    def test_teacher_can_mute_only_participant_of_own_session(self):
        session = self.create_session(status=LiveSession.Status.ACTIVE)
        SessionParticipant.objects.create(
            session=session,
            user=self.student,
            status=SessionParticipant.Status.PRESENT,
        )
        self.client.force_authenticate(self.teacher)
        response = self.client.post(
            reverse('classroom:participant-mute', args=[session.id, self.student.id]),
            {'track_sid': 'TR_audio123'},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['muted'])
        self.assertEqual(
            self.client.post(
                reverse('classroom:participant-mute', args=[session.id, self.other_student.id]),
                {'track_sid': 'TR_audio999'},
                format='json',
            ).status_code,
            404,
        )

    @override_settings(LIVEKIT_API_KEY='test', LIVEKIT_API_SECRET='test-only-not-a-real-secret-value')
    def test_revocation_denies_django_access_even_on_media_failure(self):
        session = self.create_session(status=LiveSession.Status.ACTIVE)
        enrollment = Enrollment.objects.get(group=self.group, student=self.student)
        with patch('apps.classroom.services.get_channel_layer') as layer, patch(
            'apps.classroom.services.remove_participant', new_callable=AsyncMock,
        ) as remove:
            layer.return_value.group_send = AsyncMock()
            remove.side_effect = RuntimeError('media offline')
            with self.captureOnCommitCallbacks(execute=True):
                enrollment.is_active = False
                enrollment.save(update_fields=['is_active'])
            remove.assert_awaited_once_with(session.room_name, self.student.pk)
            layer.return_value.group_send.assert_awaited_once()
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get(reverse('classroom:session-notes', args=[session.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('classroom:session-token', args=[session.pk])).status_code, 404)

    @override_settings(LIVEKIT_API_KEY='test', LIVEKIT_API_SECRET='test-only-not-a-real-secret-value')
    def test_recording_requires_consent_and_starts_once_on_teacher_join(self):
        self.session = self.create_session(status=LiveSession.Status.ACTIVE, recording_enabled=True)
        self.client.force_authenticate(self.teacher)
        token = reverse('classroom:session-token', args=[self.session.pk])
        self.assertEqual(self.client.post(token).status_code, 403)
        self.assertEqual(self.client.post(token, {'recording_consent': True}, format='json').status_code, 200)
        receiver = Mock()
        event = self._event('recorded-join')
        event.participant.identity = str(self.teacher.pk)
        receiver.receive.return_value = event
        with patch('apps.classroom.views.api.WebhookReceiver', return_value=receiver), patch(
            'apps.classroom.views.start_room_recording', new_callable=AsyncMock,
        ) as start:
            start.return_value = ('egress-test', 'unused')
            for _ in range(2):
                response = self.client.post(reverse('classroom:livekit-webhook'), data='{}', content_type='application/json')
                self.assertEqual(response.status_code, 200)
            start.assert_awaited_once()
        self.assertEqual(self.session.recordings.get().egress_id, 'egress-test')

    def test_dashboard_hides_foreign_group_and_room_page_returns_404(self):
        session = self.create_session()
        self.client.force_login(self.other_student)
        dashboard = self.client.get(reverse('student_dashboard'))
        self.assertContains(dashboard, f'href="?group={self.other_group.pk}"')
        self.assertNotContains(dashboard, f'href="?group={self.group.pk}"')
        self.assertQuerySetEqual(dashboard.context['groups'], [self.other_group])
        self.assertEqual(self.client.get(reverse('student_dashboard'), {'group': self.group.pk}).status_code, 404)
        self.assertEqual(self.client.get(reverse('classroom:session-room', args=[session.pk])).status_code, 404)

    def test_notes_reject_invalid_markup_and_attribute_types(self):
        session = self.create_session()
        self.client.force_authenticate(self.teacher)
        endpoint = reverse('classroom:session-notes', args=[session.pk])
        for node in [
            {'type': 'paragraph', 'content': None},
            {'type': 'heading', 'attrs': {'level': '<script>'}},
            {'type': 'text', 'text': 'click', 'marks': [{'type': 'link', 'attrs': {'href': 'javascript:bad()'}}]},
        ]:
            self.assertEqual(self.client.put(endpoint, {
                'version': 0, 'content': {'type': 'doc', 'content': [node]},
            }, format='json').status_code, 400)

    def test_recording_recovers_missing_file_and_ignores_late_event(self):
        session = self.create_session()
        recording = LessonRecording.objects.create(session=session, file_key='egress-test.mp4')
        complete = api.EgressInfo(egress_id='recording', status=api.EgressStatus.EGRESS_COMPLETE)
        with TemporaryDirectory() as directory, self.settings(RECORDINGS_ROOT=Path(directory)):
            _update_recording(recording, complete)
            self.assertEqual(recording.status, LessonRecording.Status.FAILED)
            Path(directory, recording.file_key).write_bytes(b'recording')
            _update_recording(recording, complete)
            self.assertEqual(recording.status, LessonRecording.Status.READY)
            _update_recording(recording, api.EgressInfo(egress_id='recording', status=api.EgressStatus.EGRESS_ACTIVE))
            self.assertEqual(recording.status, LessonRecording.Status.READY)

    def test_recording_reports_egress_failure(self):
        session = self.create_session()
        recording = LessonRecording.objects.create(session=session, file_key='egress-test.mp4')
        _update_recording(recording, api.EgressInfo(egress_id='recording', status=api.EgressStatus.EGRESS_FAILED))
        self.assertEqual(recording.status, LessonRecording.Status.FAILED)

    def test_playback_rejects_invalid_range_and_reports_missing_ready_file(self):
        session = self.create_session(status=LiveSession.Status.ENDED)
        recording = LessonRecording.objects.create(
            session=session, status=LessonRecording.Status.READY, file_key='range-test.mp4',
        )
        self.client.force_authenticate(self.student)
        url = reverse('classroom:recording-playback', args=[recording.pk])
        with TemporaryDirectory() as directory, self.settings(RECORDINGS_ROOT=Path(directory)):
            self.assertEqual(self.client.get(url).status_code, 404)
            Path(directory, recording.file_key).write_bytes(b'abcdefgh')
            response = self.client.get(url, HTTP_RANGE='bytes=20-25')
            self.assertEqual(response.status_code, 416)
            self.assertEqual(response['Content-Range'], 'bytes */8')
