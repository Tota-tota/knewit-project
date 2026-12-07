import unittest

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Assignment, Submission

User = get_user_model()


class AssignmentTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(username='teacher', password='x', role='teacher')
        self.other_teacher = User.objects.create_user(username='teacher2', password='x', role='teacher')
        self.student = User.objects.create_user(username='student', password='x', role='student')
        self.other_student = User.objects.create_user(username='student2', password='x', role='student')
        self.task = Assignment.objects.create(task_name='Задание 1', author=self.teacher)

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
        Assignment.objects.create(task_name='Чужое', author=self.other_teacher)
        self.client.force_login(self.teacher)
        resp = self.client.get(reverse('task_list'))
        self.assertEqual([t.task_name for t in resp.context['tasks']], ['Задание 1'])

    def test_other_teacher_gets_404_on_foreign_task(self):
        self.client.force_login(self.other_teacher)
        for name in ['task_detail', 'update_task', 'delete_task', 'submission_list']:
            resp = self.client.get(reverse(name, args=[self.task.id]))
            self.assertEqual(resp.status_code, 404, name)
        resp = self.client.post(reverse('update_task', args=[self.task.id]), {
            'task_name': 'Взлом', 'deadline': '2030-01-01T10:00',
        })
        self.assertEqual(resp.status_code, 404)
        self.task.refresh_from_db()
        self.assertEqual(self.task.task_name, 'Задание 1')

    def test_teacher_updates_own_task(self):
        self.client.force_login(self.teacher)
        resp = self.client.post(reverse('update_task', args=[self.task.id]), {
            'task_name': 'Изменено', 'description': '', 'deadline': '2030-01-01T10:00',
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

    def test_second_submission_does_not_create_duplicate(self):
        self.submit(self.student, 'Первый')
        resp = self.submit(self.student, 'Второй')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Submission.objects.count(), 1)
        self.assertEqual(Submission.objects.get().description, 'Первый')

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

    def test_review_rejects_unknown_status(self):
        self.submit(self.student)
        sub = Submission.objects.get()
        self.client.force_login(self.teacher)
        resp = self.client.post(reverse('review_submission', args=[sub.id]), {'status': 'hacked'})
        self.assertEqual(resp.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Submission.Status.SUBMITTED)

    @unittest.skip('блокировка: нет модели Course и зачисления (Жанболат)')
    def test_not_enrolled_student_cannot_access_task(self):
        pass
