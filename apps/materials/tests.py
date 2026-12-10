from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase

from apps.courses.models import Course
from apps.groups.models import Group, Enrollment
from apps.audit.models import AuditLog

from .models import Module, Lesson, Material


User = get_user_model()


class LearningContentTests(APITestCase):

    def setUp(self):
        cache.clear()

        self.teacher = User.objects.create_user(
            username='materials_teacher',
            role='teacher'
        )

        self.other_teacher = User.objects.create_user(
            username='materials_other_teacher',
            role='teacher'
        )

        self.student = User.objects.create_user(
            username='materials_student',
            role='student'
        )

        self.other_student = User.objects.create_user(
            username='materials_other_student',
            role='student'
        )

        self.manager = User.objects.create_user(
            username='materials_manager',
            role='manager'
        )

        self.course = Course.objects.create(
            title='Python',
            teacher=self.teacher
        )

        self.other_course = Course.objects.create(
            title='SQL',
            teacher=self.other_teacher
        )

        self.group = Group.objects.create(
            name='Python-01',
            course=self.course
        )

        self.enrollment = Enrollment.objects.create(
            group=self.group,
            student=self.student
        )

        self.module = Module.objects.create(
            title='Основы Python',
            course=self.course,
            is_published=True
        )

        self.lesson = Lesson.objects.create(
            title='Переменные',
            module=self.module,
            is_published=True
        )

        self.material = Material.objects.create(
            title='Теория',
            lesson=self.lesson,
            content='Учебный текст',
            is_published=True
        )

    def tearDown(self):
        cache.clear()

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def test_student_can_read_content(self):
        self.authenticate(self.student)

        for endpoint in ('modules', 'lessons', 'materials'):
            response = self.client.get(f'/api/{endpoint}/')

            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.data), 1)

    def test_foreign_student_cannot_read_content(self):
        self.authenticate(self.other_student)

        for endpoint in ('modules', 'lessons', 'materials'):
            response = self.client.get(f'/api/{endpoint}/')

            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.data), 0)

    def test_foreign_student_cannot_access_detail(self):
        self.authenticate(self.other_student)

        response = self.client.get(
            f'/api/materials/{self.material.id}/'
        )

        self.assertEqual(response.status_code, 404)

    def test_anonymous_access(self):
        response = self.client.get('/api/materials/')

        self.assertIn(response.status_code, (401, 403))

    def test_student_cannot_create_module(self):
        self.authenticate(self.student)

        response = self.client.post('/api/modules/', {
            'title': 'Forbidden',
            'course': self.course.id
        })

        self.assertEqual(response.status_code, 403)

    def test_student_cannot_update_material(self):
        self.authenticate(self.student)

        response = self.client.patch(
            f'/api/materials/{self.material.id}/',
            {'title': 'Forbidden'}
        )

        self.assertEqual(response.status_code, 403)

    def test_teacher_can_create_module(self):
        self.authenticate(self.teacher)

        response = self.client.post('/api/modules/', {
            'title': 'Функции',
            'course': self.course.id
        })

        self.assertEqual(response.status_code, 201)

    def test_teacher_cannot_create_foreign_module(self):
        self.authenticate(self.teacher)

        response = self.client.post('/api/modules/', {
            'title': 'Forbidden',
            'course': self.other_course.id
        })

        self.assertEqual(response.status_code, 400)

    def test_teacher_can_create_lesson(self):
        self.authenticate(self.teacher)

        response = self.client.post('/api/lessons/', {
            'title': 'Циклы',
            'module': self.module.id
        })

        self.assertEqual(response.status_code, 201)

    def test_teacher_can_create_material(self):
        self.authenticate(self.teacher)

        response = self.client.post('/api/materials/', {
            'title': 'Пример',
            'lesson': self.lesson.id,
            'content': 'print(123)'
        })

        self.assertEqual(response.status_code, 201)

    def test_teacher_can_update_material(self):
        self.authenticate(self.teacher)

        response = self.client.patch(
            f'/api/materials/{self.material.id}/',
            {'title': 'Новое название'}
        )

        self.assertEqual(response.status_code, 200)

        self.material.refresh_from_db()

        self.assertEqual(
            self.material.title,
            'Новое название'
        )

    def test_other_teacher_cannot_update_material(self):
        self.authenticate(self.other_teacher)

        response = self.client.patch(
            f'/api/materials/{self.material.id}/',
            {'title': 'Forbidden'}
        )

        self.assertEqual(response.status_code, 404)

    def test_unpublished_module_hides_content(self):
        self.module.is_published = False
        self.module.save()

        self.authenticate(self.student)

        for endpoint in ('modules', 'lessons', 'materials'):
            response = self.client.get(f'/api/{endpoint}/')

            self.assertEqual(len(response.data), 0)

    def test_unpublished_lesson_hides_material(self):
        self.lesson.is_published = False
        self.lesson.save()

        self.authenticate(self.student)

        response = self.client.get('/api/materials/')

        self.assertEqual(len(response.data), 0)

    def test_unpublished_material_is_hidden(self):
        self.material.is_published = False
        self.material.save()

        self.authenticate(self.student)

        response = self.client.get('/api/materials/')

        self.assertEqual(len(response.data), 0)

    def test_teacher_can_read_drafts(self):
        self.material.is_published = False
        self.material.save()

        self.authenticate(self.teacher)

        response = self.client.get('/api/materials/')

        self.assertEqual(len(response.data), 1)

    def test_inactive_enrollment(self):
        self.enrollment.is_active = False
        self.enrollment.save()

        self.authenticate(self.student)

        response = self.client.get('/api/materials/')

        self.assertEqual(len(response.data), 0)

    def test_inactive_group(self):
        self.group.is_active = False
        self.group.save()

        self.authenticate(self.student)

        response = self.client.get('/api/materials/')

        self.assertEqual(len(response.data), 0)

    def test_inactive_course(self):
        self.course.is_active = False
        self.course.save()

        self.authenticate(self.student)

        response = self.client.get('/api/materials/')

        self.assertEqual(len(response.data), 0)

    def test_empty_draft_allowed(self):
        self.authenticate(self.teacher)

        response = self.client.post('/api/materials/', {
            'title': 'Черновик',
            'lesson': self.lesson.id,
            'is_published': False
        })

        self.assertEqual(response.status_code, 201)

    def test_empty_published_material_forbidden(self):
        self.authenticate(self.teacher)

        response = self.client.post('/api/materials/', {
            'title': 'Пустой материал',
            'lesson': self.lesson.id,
            'is_published': True
        })

        self.assertEqual(response.status_code, 400)

    def test_cannot_clear_published_material(self):
        self.authenticate(self.teacher)

        response = self.client.patch(
            f'/api/materials/{self.material.id}/',
            {'content': '', 'external_url': ''}
        )

        self.assertEqual(response.status_code, 400)

    def test_manager_can_read_content(self):
        self.authenticate(self.manager)

        response = self.client.get('/api/materials/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

    def test_delete_not_allowed(self):
        self.authenticate(self.teacher)

        response = self.client.delete(
            f'/api/materials/{self.material.id}/'
        )

        self.assertEqual(response.status_code, 405)

    def test_module_creation_logged(self):
        self.authenticate(self.teacher)

        response = self.client.post('/api/modules/', {
            'title': 'Audit test',
            'course': self.course.id
        })

        self.assertEqual(response.status_code, 201)

        self.assertTrue(
            AuditLog.objects.filter(
                actor=self.teacher,
                action='module_created',
                target_id=response.data['id']
            ).exists()
        )

    def test_material_update_logged(self):
        self.authenticate(self.teacher)

        response = self.client.patch(
            f'/api/materials/{self.material.id}/',
            {'title': 'Updated'}
        )

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            AuditLog.objects.filter(
                actor=self.teacher,
                action='material_updated',
                target_id=self.material.id
            ).exists()
        )