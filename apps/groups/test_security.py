from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase
from rest_framework.test import APIClient
from apps.courses.models import Course
from apps.groups.models import Group, Enrollment

User = get_user_model()


class APISecurityTests(APITestCase):

    def setUp(self):
        cache.clear()

        self.student = User.objects.create_user(
            username='security_student',
            role='student'
        )

        self.other_student = User.objects.create_user(
            username='other_security_student',
            role='student'
        )

    def tearDown(self):
        cache.clear()

    def test_api_rate_limit(self):
        self.client.force_authenticate(user=self.student)

        for _ in range(120):
            response = self.client.get('/api/groups/')
            self.assertEqual(response.status_code, 200)

        response = self.client.get('/api/groups/')
        self.assertEqual(response.status_code, 429)

    def test_separate_user_limits(self):
        self.client.force_authenticate(user=self.student)

        for _ in range(120):
            self.client.get('/api/groups/')

        response = self.client.get('/api/groups/')
        self.assertEqual(response.status_code, 429)

        self.client.force_authenticate(user=self.other_student)

        response = self.client.get('/api/groups/')
        self.assertEqual(response.status_code, 200)


class AccessSecurityTests(APITestCase):

    def setUp(self):
        cache.clear()

        self.teacher = User.objects.create_user(
            username='teacher_security',
            role='teacher'
        )

        self.student = User.objects.create_user(
            username='student_security',
            role='student'
        )

        self.parent = User.objects.create_user(
            username='parent_security',
            role='parent'
        )

        self.course = Course.objects.create(
            title='Python',
            teacher=self.teacher
        )

        self.group = Group.objects.create(
            name='Python-01',
            course=self.course
        )

    def tearDown(self):
        cache.clear()

    def test_parent_cannot_create_group(self):
        self.client.force_authenticate(user=self.parent)

        response = self.client.post('/api/groups/', {
            'name': 'Forbidden',
            'course': self.course.id
        }, format='json')

        self.assertEqual(response.status_code, 403)

    def test_anonymous_cannot_enroll(self):
        response = self.client.post(
            f'/api/groups/{self.group.id}/enrollments/',
            {'student': self.student.id},
            format='json'
        )

        self.assertEqual(response.status_code, 403)

    def test_inactive_student_cannot_enroll(self):
        self.student.is_active = False
        self.student.save()

        self.client.force_authenticate(user=self.teacher)

        response = self.client.post(
            f'/api/groups/{self.group.id}/enrollments/',
            {'student': self.student.id},
            format='json'
        )

        self.assertEqual(response.status_code, 400)

    def test_cannot_enroll_in_inactive_group(self):
        self.group.is_active = False
        self.group.save()

        self.client.force_authenticate(user=self.teacher)

        response = self.client.post(
            f'/api/groups/{self.group.id}/enrollments/',
            {'student': self.student.id},
            format='json'
        )

        self.assertEqual(response.status_code, 404)

    def test_api_post_without_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.teacher)

        response = client.post('/api/groups/', {
            'name': 'CSRF-Test',
            'course': self.course.id
        }, format='json')

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            Group.objects.filter(name='CSRF-Test').exists()
        )