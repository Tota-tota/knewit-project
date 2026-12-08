from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from apps.groups.models import Group, Enrollment

from .models import Course

User = get_user_model()


class CourseAPITest(APITestCase):

    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin_test',
            password='test12345',
            role='admin'
        )

        self.teacher = User.objects.create_user(
            username='teacher_test',
            password='test12345',
            role='teacher'
        )

        self.other_teacher = User.objects.create_user(
            username='other_teacher',
            password='test12345',
            role='teacher'
        )

        self.student = User.objects.create_user(
            username='student_test',
            password='test12345',
            role='student'
        )

        self.course = Course.objects.create(
            title='Python',
            teacher=self.teacher
        )

        self.other_course = Course.objects.create(
            title='SQL',
            teacher=self.other_teacher
        )

    def test_admin_courses(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get('/api/courses/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_teacher_courses(self):
        self.client.force_authenticate(user=self.teacher)
        response = self.client.get('/api/courses/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

    def test_student_courses(self):
        self.client.force_authenticate(user=self.student)
        response = self.client.get('/api/courses/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_anonymous_access(self):
        response = self.client.get('/api/courses/')

        self.assertEqual(response.status_code, 403)

    def test_course_detail(self):
        self.client.force_authenticate(user=self.teacher)
        response = self.client.get(
            f'/api/courses/{self.course.id}/'
        )

        self.assertEqual(response.status_code, 200)

    def test_other_teacher_course(self):
        self.client.force_authenticate(user=self.teacher)
        response = self.client.get(
            f'/api/courses/{self.other_course.id}/'
        )

        self.assertEqual(response.status_code, 404)

    def test_course_not_found(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get('/api/courses/99999/')

        self.assertEqual(response.status_code, 404)


    def test_enrolled_student_courses(self):
        group = Group.objects.create(
            name='Python-01',
            course=self.course
        )

        Enrollment.objects.create(
            group=group,
            student=self.student
        )

        self.client.force_authenticate(user=self.student)
        response = self.client.get('/api/courses/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['id'], self.course.id)

    def test_student_cannot_access_foreign_course(self):
        self.client.force_authenticate(user=self.student)

        response = self.client.get(
            f'/api/courses/{self.other_course.id}/'
        )

        self.assertEqual(response.status_code, 404)

    def test_inactive_enrollment(self):
        group = Group.objects.create(
            name='Python-01',
            course=self.course
        )

        Enrollment.objects.create(
            group=group,
            student=self.student,
            is_active=False
        )

        self.client.force_authenticate(user=self.student)
        response = self.client.get('/api/courses/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_inactive_group(self):
        group = Group.objects.create(
            name='Python-01',
            course=self.course,
            is_active=False
        )

        Enrollment.objects.create(
            group=group,
            student=self.student
        )

        self.client.force_authenticate(user=self.student)
        response = self.client.get('/api/courses/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_course_not_duplicated(self):
        for name in ['Python-01', 'Python-02']:
            group = Group.objects.create(
                name=name,
                course=self.course
            )

            Enrollment.objects.create(
                group=group,
                student=self.student
            )

        self.client.force_authenticate(user=self.student)
        response = self.client.get('/api/courses/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)