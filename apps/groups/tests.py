from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from rest_framework.test import APITestCase

from apps.courses.models import Course
from .models import Group, Enrollment

User = get_user_model()


class GroupAPITest(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            username='admin',
            role='admin'
        )

        cls.manager = User.objects.create_user(
            username='manager',
            role='manager'
        )

        cls.teacher = User.objects.create_user(
            username='teacher',
            role='teacher'
        )

        cls.other_teacher = User.objects.create_user(
            username='other_teacher',
            role='teacher'
        )

        cls.student = User.objects.create_user(
            username='student',
            role='student'
        )

        cls.other_student = User.objects.create_user(
            username='other_student',
            role='student'
        )

        cls.course = Course.objects.create(
            title='Python',
            teacher=cls.teacher
        )

        cls.other_course = Course.objects.create(
            title='SQL',
            teacher=cls.other_teacher
        )

        cls.group = Group.objects.create(
            name='Python-01',
            course=cls.course
        )

        cls.other_group = Group.objects.create(
            name='SQL-01',
            course=cls.other_course
        )

        cls.enrollment = Enrollment.objects.create(
            group=cls.group,
            student=cls.student
        )

    def test_admin_groups(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get('/api/groups/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_manager_groups(self):
        self.client.force_authenticate(user=self.manager)
        response = self.client.get('/api/groups/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_teacher_groups(self):
        self.client.force_authenticate(user=self.teacher)
        response = self.client.get('/api/groups/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['id'], self.group.id)

    def test_student_groups(self):
        self.client.force_authenticate(user=self.student)
        response = self.client.get('/api/groups/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['id'], self.group.id)

    def test_student_without_enrollment(self):
        self.client.force_authenticate(user=self.other_student)
        response = self.client.get('/api/groups/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_group_detail(self):
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            f'/api/groups/{self.group.id}/'
        )

        self.assertEqual(response.status_code, 200)

    def test_foreign_group(self):
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            f'/api/groups/{self.other_group.id}/'
        )

        self.assertEqual(response.status_code, 404)

    def test_inactive_enrollment(self):
        self.enrollment.is_active = False
        self.enrollment.save()

        self.client.force_authenticate(user=self.student)
        response = self.client.get('/api/groups/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_inactive_group(self):
        self.group.is_active = False
        self.group.save()

        self.client.force_authenticate(user=self.student)
        response = self.client.get('/api/groups/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_inactive_course(self):
        self.course.is_active = False
        self.course.save()

        self.client.force_authenticate(user=self.student)
        response = self.client.get('/api/groups/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_duplicate_enrollment(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Enrollment.objects.create(
                    group=self.group,
                    student=self.student
                )

    def test_anonymous_access(self):
        response = self.client.get('/api/groups/')

        self.assertEqual(response.status_code, 403)