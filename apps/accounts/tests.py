from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.assignments.models import Assignment, Submission
from apps.classroom.models import LessonRecording, LiveSession
from apps.courses.models import Course
from apps.groups.models import Enrollment, Group
from apps.materials.models import Lesson, Module


class RoleLoginTests(TestCase):
    def setUp(self):
        for role in ["teacher", "student", "manager", "parent"]:
            User.objects.create_user(username=role, password="Test-pass-123", role=role)

    def login(self, username):
        return self.client.post(reverse("login"), {"username": username, "password": "Test-pass-123"})

    def test_redirect_by_role(self):
        for role in ["teacher", "student", "manager"]:
            response = self.login(role)
            self.assertRedirects(response, reverse(f"{role}_dashboard"))
            self.client.logout()

    def test_role_without_cabinet_stays_on_login(self):
        response = self.login("parent")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Кабинет для этой роли пока не готов")

    def test_wrong_role_is_forbidden(self):
        self.login("student")
        self.assertEqual(self.client.get(reverse("manager_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("teacher_dashboard")).status_code, 403)

    def test_anonymous_is_sent_to_login(self):
        response = self.client.get(reverse("student_dashboard"))
        self.assertRedirects(response, reverse("login") + "?next=" + reverse("student_dashboard"))

    def test_password_is_hashed(self):
        user = User.objects.get(username="student")
        self.assertNotEqual(user.password, "Test-pass-123")
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))


class LearningDashboardOverviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(username='teacher-a', password='pass', role='teacher')
        cls.other_teacher = User.objects.create_user(username='teacher-b', password='pass', role='teacher')
        cls.student = User.objects.create_user(username='student-a', password='pass', role='student')

        cls.course = Course.objects.create(title='Python', teacher=cls.teacher)
        cls.group = Group.objects.create(name='PY-1', course=cls.course)
        Enrollment.objects.create(group=cls.group, student=cls.student)
        module = Module.objects.create(title='Основы', course=cls.course, is_published=True)
        lesson = Lesson.objects.create(title='Циклы', module=module, is_published=True)
        cls.session = LiveSession.objects.create(lesson=lesson, group=cls.group, teacher=cls.teacher)
        LessonRecording.objects.create(
            session=cls.session, status=LessonRecording.Status.READY,
            file_key='safe.mp4', duration_seconds=120,
        )
        cls.assignment = Assignment.objects.create(
            task_name='Циклы: практика', author=cls.teacher, group=cls.group,
        )

        other_course = Course.objects.create(title='Секретный курс', teacher=cls.other_teacher)
        other_group = Group.objects.create(name='SECRET', course=other_course)
        other_module = Module.objects.create(title='Скрытый модуль', course=other_course, is_published=True)
        other_lesson = Lesson.objects.create(title='Скрытый урок', module=other_module, is_published=True)
        other_session = LiveSession.objects.create(
            lesson=other_lesson, group=other_group, teacher=cls.other_teacher,
        )
        LessonRecording.objects.create(
            session=other_session, status=LessonRecording.Status.READY, file_key='secret.mp4',
        )
        Assignment.objects.create(
            task_name='Секретное задание', author=cls.other_teacher, group=other_group,
        )

    def test_student_overview_shows_only_enrolled_group_data(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse('student_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Циклы: практика')
        self.assertContains(response, 'Циклы')
        self.assertContains(response, 'Доступные записи')
        self.assertNotContains(response, 'Секретное задание')
        self.assertNotContains(response, 'Скрытый урок')

    def test_teacher_overview_counts_pending_reviews_and_hides_other_teacher(self):
        Submission.objects.create(
            assignment=self.assignment, student=self.student, description='Решение',
        )
        self.client.force_login(self.teacher)
        response = self.client.get(reverse('teacher_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['overview']['pending_review_count'], 1)
        self.assertEqual(response.context['overview']['recording_count'], 1)
        self.assertContains(response, 'Циклы: практика')
        self.assertNotContains(response, 'Секретное задание')

    def test_student_dashboard_shows_own_latest_attempt_for_each_assignment(self):
        peer = User.objects.create_user(username='student-peer', role='student')
        Enrollment.objects.create(group=self.group, student=peer)
        second_assignment = Assignment.objects.create(
            task_name='Вторая практика', author=self.teacher, group=self.group,
        )
        Submission.objects.create(
            assignment=self.assignment, student=self.student, description='Первая попытка',
            status=Submission.Status.NEEDS_REVISION, teacher_comment='Старый комментарий',
        )
        latest = Submission.objects.create(
            assignment=self.assignment, student=self.student, attempt=2,
            description='Исправленная работа', status=Submission.Status.ACCEPTED,
            teacher_comment='Актуальный комментарий',
        )
        Submission.objects.create(
            assignment=self.assignment, student=peer, attempt=3,
            description='Чужая работа', teacher_comment='Чужой комментарий',
        )
        second = Submission.objects.create(
            assignment=second_assignment, student=self.student, description='Отдельная работа',
        )

        self.client.force_login(self.student)
        response = self.client.get(reverse('student_dashboard'))

        self.assertEqual(response.status_code, 200)
        expected = {self.assignment.pk: latest, second_assignment.pk: second}
        for key in ('assignment_rows', 'dashboard_assignment_rows'):
            self.assertEqual({assignment.pk: submission for assignment, submission in response.context[key]}, expected)
        self.assertContains(response, 'Актуальный комментарий')
        self.assertNotContains(response, 'Старый комментарий')
        self.assertNotContains(response, 'Чужой комментарий')

    def test_upcoming_deadlines_exclude_overdue_assignments_and_sort_by_deadline(self):
        now = timezone.now()
        self.assignment.deadline = now + timedelta(days=3)
        self.assignment.save(update_fields=['deadline'])
        earlier = Assignment.objects.create(
            task_name='Следующее задание', author=self.teacher, group=self.group,
            deadline=now + timedelta(days=1),
        )
        Assignment.objects.bulk_create([
            Assignment(
                task_name=f'Просроченное задание {index}', author=self.teacher,
                group=self.group, deadline=now - timedelta(days=index),
            )
            for index in range(1, 6)
        ])
        for user in (self.teacher, self.student):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(reverse(f'{user.role}_dashboard'))
                self.assertEqual(response.status_code, 200)
                rows = response.context['dashboard_assignment_rows']
                self.assertEqual([assignment.pk for assignment, _ in rows], [earlier.pk, self.assignment.pk])
                self.assertContains(response, 'Просроченное задание 1')

    def test_active_session_stays_first_with_five_newer_scheduled_sessions(self):
        self.session.status = LiveSession.Status.ACTIVE
        self.session.save(update_fields=['status'])
        LiveSession.objects.bulk_create([
            LiveSession(lesson_id=self.session.lesson_id, group=self.group, teacher=self.teacher)
            for _ in range(5)
        ])
        for user in (self.teacher, self.student):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(reverse(f'{user.role}_dashboard'))
                self.assertEqual(response.status_code, 200)
                sessions = list(response.context['dashboard_sessions'])
                self.assertEqual(len(sessions), 5)
                self.assertEqual(sessions[0].pk, self.session.pk)
