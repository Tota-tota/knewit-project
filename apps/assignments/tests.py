import unittest

from django.contrib.auth import get_user_model
from django.conf import settings
from django.db import connection
from django.db.models.deletion import ProtectedError
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from .models import Assignment, Submission
from apps.courses.models import Course
from apps.groups.models import Enrollment, Group

User = get_user_model()


class AssignmentTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(username='teacher', password='x', role='teacher')
        self.other_teacher = User.objects.create_user(username='teacher2', password='x', role='teacher')
        self.student = User.objects.create_user(username='student', password='x', role='student')
        self.other_student = User.objects.create_user(username='student2', password='x', role='student')
        self.course = Course.objects.create(title='Курс', teacher=self.teacher)
        self.group = Group.objects.create(name='Группа 1', course=self.course)
        self.other_group = Group.objects.create(name='Группа 2', course=self.course)
        Enrollment.objects.create(group=self.group, student=self.student)
        Enrollment.objects.create(group=self.other_group, student=self.other_student)
        self.task = Assignment.objects.create(task_name='Задание 1', author=self.teacher, group=self.group)

    def submit(self, user, text='Мой ответ'):
        self.client.force_login(user)
        return self.client.post(reverse('submit_task', args=[self.task.id]), {'description': text})


    def test_anonymous_redirected_to_login(self):
        for name, args in [
            ('task_list', []),
            ('create_task', []),
            ('task_detail', [self.task.id]),
            ('submit_task', [self.task.id]),
            ('my_submission', [self.task.id]),
        ]:
            resp = self.client.get(reverse(name, args=args))
            self.assertEqual(resp.status_code, 302, name)
            self.assertIn(reverse('login'), resp.url, name)

    def test_student_cannot_use_teacher_pages(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('task_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('create_task')).status_code, 403)

    def test_teacher_cannot_submit(self):
        resp = self.submit(self.teacher)
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(Submission.objects.exists())


    def test_teacher_creates_task_and_becomes_author(self):
        self.client.force_login(self.teacher)
        resp = self.client.post(reverse('create_task'), {
            'task_name': 'Новое',
            'description': '',
            'group': self.group.id,
            'deadline': '2030-01-01T10:00',
            'author': self.other_teacher.id,  # подмена автора игнорируется
        })
        self.assertEqual(resp.status_code, 302)
        task = Assignment.objects.get(task_name='Новое')
        self.assertEqual(task.author, self.teacher)

    def test_create_task_rejects_invalid_data(self):
        self.client.force_login(self.teacher)
        resp = self.client.post(reverse('create_task'), {'task_name': '', 'deadline': 'не дата'})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['form'].errors)
        self.assertEqual(Assignment.objects.count(), 1)

    def test_teacher_sees_only_own_tasks(self):
        other_course = Course.objects.create(title='Чужой курс', teacher=self.other_teacher)
        other_group = Group.objects.create(name='Чужая группа', course=other_course)
        Assignment.objects.create(task_name='Чужое', author=self.other_teacher, group=other_group)
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse('task_list'))
        self.assertEqual([t.task_name for t in resp.context['tasks']], ['Задание 1'])

    def test_other_teacher_gets_404_on_foreign_task(self):
        self.client.force_login(self.other_teacher)
        for name in ['task_detail', 'update_task', 'delete_task', 'submission_list']:
            resp = self.client.get(reverse(name, args=[self.task.id]))
            self.assertEqual(resp.status_code, 404, name)
        resp = self.client.post(reverse('update_task', args=[self.task.id]), {
            'task_name': 'Взлом', 'group': self.group.id, 'deadline': '2030-01-01T10:00',
        })
        self.assertEqual(resp.status_code, 404)
        self.task.refresh_from_db()
        self.assertEqual(self.task.task_name, 'Задание 1')

    def test_teacher_updates_own_task(self):
        self.client.force_login(self.teacher)
        resp = self.client.post(reverse('update_task', args=[self.task.id]), {
            'task_name': 'Изменено', 'description': '', 'group': self.group.id,
            'deadline': '2030-01-01T10:00',
        })
        self.assertEqual(resp.status_code, 302)
        self.task.refresh_from_db()
        self.assertEqual(self.task.task_name, 'Изменено')


    def test_student_submits_answer(self):
        resp = self.submit(self.student)
        self.assertRedirects(resp, reverse('my_submission', args=[self.task.id]), fetch_redirect_response=False)
        sub = Submission.objects.get()
        self.assertEqual(sub.student, self.student)
        self.assertEqual(sub.assignment, self.task)
        self.assertEqual(sub.status, Submission.Status.SUBMITTED)

    def test_blank_answer_rejected(self):
        resp = self.submit(self.student, text='   ')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['form'].errors)
        self.assertFalse(Submission.objects.exists())

    def test_resubmission_creates_new_attempt_and_keeps_old(self):
        self.submit(self.student, 'Первый')
        first = Submission.objects.get()
        first.status = Submission.Status.NEEDS_REVISION
        first.teacher_comment = 'Доработай'
        first.save()

        resp = self.submit(self.student, 'Второй')
        self.assertEqual(resp.status_code, 302)

        first.refresh_from_db()
        self.assertEqual(
            (first.attempt, first.description, first.status, first.teacher_comment),
            (1, 'Первый', Submission.Status.NEEDS_REVISION, 'Доработай'),
        )
        second = Submission.objects.get(attempt=2)
        self.assertEqual((second.description, second.status), ('Второй', Submission.Status.SUBMITTED))

        resp = self.client.get(reverse('my_submission', args=[self.task.id]))
        self.assertEqual(resp.context['submissions'], [first, second])
        self.assertEqual(resp.context['submission'], second)

    def test_resubmission_blocked_after_accepted(self):
        self.submit(self.student, 'Первый')
        Submission.objects.update(status=Submission.Status.ACCEPTED)
        resp = self.submit(self.student, 'Второй')
        self.assertRedirects(resp, reverse('my_submission', args=[self.task.id]), fetch_redirect_response=False)
        self.assertEqual(Submission.objects.count(), 1)

    def test_teacher_sees_all_attempts_and_reviews_each(self):
        self.submit(self.student, 'Первый')
        Submission.objects.update(status=Submission.Status.NEEDS_REVISION, teacher_comment='Доработай')
        self.submit(self.student, 'Второй')
        first, second = Submission.objects.order_by('attempt')

        self.client.force_login(self.teacher)
        resp = self.client.get(reverse('submission_list', args=[self.task.id]))
        self.assertEqual(list(resp.context['submissions']), [first, second])

        self.client.post(reverse('review_submission', args=[second.id]), {
            'status': Submission.Status.ACCEPTED, 'teacher_comment': 'Отлично',
        })
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.status, first.teacher_comment), (Submission.Status.NEEDS_REVISION, 'Доработай'))
        self.assertEqual((second.status, second.teacher_comment), (Submission.Status.ACCEPTED, 'Отлично'))

    def test_late_submission_allowed(self):
        Assignment.objects.filter(id=self.task.id).update(deadline='2000-01-01T00:00Z')
        self.submit(self.student)
        self.assertTrue(Submission.objects.exists())

    def test_student_cannot_see_foreign_submission(self):
        self.submit(self.student)
        self.client.force_login(self.other_student)
        resp = self.client.get(reverse('my_submission', args=[self.task.id]))
        self.assertEqual(resp.status_code, 404)


    def test_teacher_reviews_submission_and_student_sees_result(self):
        self.submit(self.student)
        sub = Submission.objects.get()

        self.client.force_login(self.teacher)
        resp = self.client.get(reverse('submission_list', args=[self.task.id]))
        self.assertEqual(list(resp.context['submissions']), [sub])

        resp = self.client.post(reverse('review_submission', args=[sub.id]), {
            'status': Submission.Status.ACCEPTED, 'teacher_comment': 'Отлично',
        })
        self.assertRedirects(resp, reverse('submission_list', args=[self.task.id]), fetch_redirect_response=False)

        self.client.force_login(self.student)
        resp = self.client.get(reverse('my_submission', args=[self.task.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['submission'].status, Submission.Status.ACCEPTED)
        self.assertEqual(resp.context['submission'].teacher_comment, 'Отлично')

    def test_other_teacher_cannot_review(self):
        self.submit(self.student)
        sub = Submission.objects.get()
        self.client.force_login(self.other_teacher)
        resp = self.client.post(reverse('review_submission', args=[sub.id]), {
            'status': Submission.Status.ACCEPTED, 'teacher_comment': 'Взлом',
        })
        self.assertEqual(resp.status_code, 404)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Submission.Status.SUBMITTED)

    def test_teacher_cannot_assign_foreign_group(self):
        foreign_course = Course.objects.create(title='Другой курс', teacher=self.other_teacher)
        foreign_group = Group.objects.create(name='Чужая группа', course=foreign_course)
        self.client.force_login(self.teacher)
        resp = self.client.post(reverse('create_task'), {
            'task_name': 'Взлом',
            'group': foreign_group.id,
            'deadline': '2030-01-01T10:00',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['form'].errors['group'])
        self.assertFalse(Assignment.objects.filter(task_name='Взлом').exists())

    def test_review_rejects_unknown_status(self):
        self.submit(self.student)
        sub = Submission.objects.get()
        self.client.force_login(self.teacher)
        resp = self.client.post(reverse('review_submission', args=[sub.id]), {'status': 'hacked'})
        self.assertEqual(resp.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Submission.Status.SUBMITTED)

    def test_not_enrolled_student_cannot_access_task(self):
        outsider = User.objects.create_user(username='outsider', password='x', role='student')
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(reverse('submit_task', args=[self.task.id])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse('submit_task', args=[self.task.id]), {'description': 'Взлом'}).status_code,
            404,
        )
        self.assertFalse(Submission.objects.filter(student=outsider).exists())

    def test_student_from_other_group_cannot_access_or_submit(self):
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get(reverse('submit_task', args=[self.task.id])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse('submit_task', args=[self.task.id]), {'description': 'Чужой ответ'}).status_code,
            404,
        )
        self.assertEqual(self.client.get(reverse('my_submission', args=[self.task.id])).status_code, 404)
        self.assertFalse(Submission.objects.filter(student=self.other_student).exists())

    def test_inactive_enrollment_group_or_course_denies_access(self):
        for model, field in [
            (Enrollment.objects.get(group=self.group, student=self.student), 'enrollment'),
            (self.group, 'group'),
            (self.course, 'course'),
        ]:
            if field == 'enrollment':
                model.is_active = False
            else:
                model.is_active = False
            model.save(update_fields=['is_active'])
            self.client.force_login(self.student)
            self.assertEqual(self.client.get(reverse('submit_task', args=[self.task.id])).status_code, 404)
            model.is_active = True
            model.save(update_fields=['is_active'])

    def test_legacy_task_without_group_is_not_available_to_students(self):
        legacy = Assignment.objects.create(task_name='Старое', author=self.teacher)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse('submit_task', args=[legacy.id])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse('submit_task', args=[legacy.id]), {'description': 'Ответ'}).status_code,
            404,
        )

    def test_submission_history_protects_assignment_from_deletion(self):
        self.submit(self.student)
        with self.assertRaises(ProtectedError):
            self.task.delete()

        self.client.force_login(self.teacher)
        resp = self.client.post(reverse('delete_task', args=[self.task.id]))
        self.assertRedirects(resp, reverse('task_detail', args=[self.task.id]), fetch_redirect_response=False)
        self.assertTrue(Assignment.objects.filter(id=self.task.id).exists())
        self.assertTrue(Submission.objects.filter(assignment_id=self.task.id).exists())

    def test_cannot_accept_older_attempt_when_newer_exists(self):
        self.submit(self.student, 'Первый')
        Submission.objects.update(status=Submission.Status.NEEDS_REVISION)
        self.submit(self.student, 'Второй')
        first = Submission.objects.get(attempt=1)
        self.client.force_login(self.teacher)
        resp = self.client.post(reverse('review_submission', args=[first.id]), {
            'status': Submission.Status.ACCEPTED,
            'teacher_comment': 'Поздняя проверка',
        })
        self.assertEqual(resp.status_code, 200)
        first.refresh_from_db()
        self.assertEqual(first.status, Submission.Status.NEEDS_REVISION)
        self.assertTrue(resp.context['form'].errors['status'])


class SubmissionAttemptsMigrationTests(TransactionTestCase):

    def test_existing_submissions_survive_migration(self):
        executor = MigrationExecutor(connection)
        old = [('assignments', '0001_initial')]
        executor.migrate(old)
        apps_old = executor.loader.project_state(old).apps
        UserOld = apps_old.get_model(*settings.AUTH_USER_MODEL.split('.'))
        teacher = UserOld.objects.create(username='t_mig', role='teacher')
        student = UserOld.objects.create(username='s_mig', role='student')
        task = apps_old.get_model('assignments', 'Assignment').objects.create(task_name='Старое', author_id=teacher.id)
        apps_old.get_model('assignments', 'Submission').objects.create(
            assignment_id=task.id, student_id=student.id, description='Старый ответ',
            status='needs_revision', teacher_comment='Комментарий',
        )

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

        sub = Submission.objects.get(student_id=student.id)
        self.assertEqual(
            (sub.attempt, sub.description, sub.status, sub.teacher_comment),
            (1, 'Старый ответ', 'needs_revision', 'Комментарий'),
        )
