from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase

from apps.courses.models import Course
from apps.groups.models import Group, Enrollment
from .models import AuditLog

User = get_user_model()


class AuditLogTests(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            username='audit_teacher',
            password='TestPassword123!',
            role='teacher'
        )

        cls.student = User.objects.create_user(
            username='audit_student',
            role='student'
        )

        cls.admin = User.objects.create_superuser(
            username='audit_admin',
            password='TestPassword123!'
        )

        cls.course = Course.objects.create(
            title='Python',
            teacher=cls.teacher
        )

        cls.group = Group.objects.create(
            name='Python-01',
            course=cls.course
        )

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_login_logged(self):
        response = self.client.post('/login/', {
            'username': 'audit_teacher',
            'password': 'TestPassword123!'
        })

        self.assertEqual(response.status_code, 302)

        self.assertTrue(AuditLog.objects.filter(
            actor=self.teacher,
            action=AuditLog.Action.LOGIN
        ).exists())

    def test_logout_logged(self):
        self.client.force_login(self.teacher)
        self.client.post('/logout/')

        self.assertTrue(AuditLog.objects.filter(
            actor=self.teacher,
            action=AuditLog.Action.LOGOUT
        ).exists())

    def test_group_creation_logged(self):
        self.client.force_authenticate(user=self.teacher)

        response = self.client.post('/api/groups/', {
            'name': 'Python-02',
            'course': self.course.id
        }, format='json')

        self.assertEqual(response.status_code, 201)

        self.assertTrue(AuditLog.objects.filter(
            actor=self.teacher,
            action=AuditLog.Action.GROUP_CREATED,
            target_id=response.data['id']
        ).exists())

    def test_enrollment_logged(self):
        self.client.force_authenticate(user=self.teacher)

        response = self.client.post(
            f'/api/groups/{self.group.id}/enrollments/',
            {'student': self.student.id},
            format='json'
        )

        self.assertEqual(response.status_code, 201)

        self.assertTrue(AuditLog.objects.filter(
            actor=self.teacher,
            action=AuditLog.Action.STUDENT_ENROLLED,
            target_id=response.data['id']
        ).exists())

    def test_removal_logged(self):
        enrollment = Enrollment.objects.create(
            group=self.group,
            student=self.student
        )

        self.client.force_authenticate(user=self.teacher)

        response = self.client.delete(
            f'/api/groups/{self.group.id}/enrollments/{self.student.id}/'
        )

        self.assertEqual(response.status_code, 204)

        self.assertTrue(AuditLog.objects.filter(
            actor=self.teacher,
            action=AuditLog.Action.STUDENT_REMOVED,
            target_id=enrollment.id
        ).exists())

    def test_restore_logged(self):
        enrollment = Enrollment.objects.create(
            group=self.group,
            student=self.student,
            is_active=False
        )

        self.client.force_authenticate(user=self.teacher)

        response = self.client.post(
            f'/api/groups/{self.group.id}/enrollments/',
            {'student': self.student.id},
            format='json'
        )

        self.assertEqual(response.status_code, 200)

        self.assertTrue(AuditLog.objects.filter(
            actor=self.teacher,
            action=AuditLog.Action.ENROLLMENT_RESTORED,
            target_id=enrollment.id
        ).exists())

    def test_admin_can_view_logs(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            '/admin/audit/auditlog/'
        )

        self.assertEqual(response.status_code, 200)

    def test_staff_cannot_view_logs(self):
        self.teacher.is_staff = True
        self.teacher.save()

        self.client.force_login(self.teacher)

        response = self.client.get(
            '/admin/audit/auditlog/'
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_cannot_add_log(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            '/admin/audit/auditlog/add/'
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_cannot_delete_log(self):
        self.client.force_login(self.admin)

        log = AuditLog.objects.first()

        response = self.client.post(
            f'/admin/audit/auditlog/{log.id}/delete/',
            {'post': 'yes'}
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            AuditLog.objects.filter(pk=log.pk).exists()
        )

    def test_admin_cannot_edit_log(self):
        self.client.force_login(self.admin)

        log = AuditLog.objects.first()

        response = self.client.post(
            f'/admin/audit/auditlog/{log.id}/change/',
            {'action': 'logout'}
        )

        self.assertEqual(response.status_code, 403)