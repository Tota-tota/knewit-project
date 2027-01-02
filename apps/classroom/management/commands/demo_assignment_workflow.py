from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.assignments.models import Assignment, Submission
from apps.groups.models import Enrollment
from apps.materials.models import Lesson

from .seed_classroom_demo import MARKER, STUDENTS, TEACHER, _require_demo_database


def _expect(response, status, step, *, location=None, text=None):
    if response.status_code != status:
        raise CommandError(f'{step}: expected HTTP {status}, got {response.status_code}.')
    if location is not None and response.get('Location') != location:
        raise CommandError(f'{step}: unexpected redirect.')
    if text is not None and text not in response.content.decode(response.charset):
        raise CommandError(f'{step}: expected content missing.')


def _post_form(client, url, fields, step):
    _expect(client.get(url, secure=True), 200, f'{step} form')
    csrf_cookie = client.cookies.get(settings.CSRF_COOKIE_NAME)
    if csrf_cookie is None:
        raise CommandError(f'{step}: missing CSRF cookie.')
    return client.post(url, {**fields, 'csrfmiddlewaretoken': csrf_cookie.value}, secure=True,
                       HTTP_REFERER=f'https://testserver{url}')


class Command(BaseCommand):
    help = 'Run the lesson, submission and review workflow on seeded knewit_demo data, then roll back.'

    def add_arguments(self, parser):
        parser.add_argument('--confirm-demo-database', required=True)

    def handle(self, *args, **options):
        _require_demo_database(options['confirm_demo_database'])
        try:
            with override_settings(ALLOWED_HOSTS=['testserver']), transaction.atomic():
                self._run_workflow()
                transaction.set_rollback(True)
        except (Lesson.DoesNotExist, Enrollment.DoesNotExist, get_user_model().DoesNotExist) as exc:
            raise CommandError('Demo data missing. Run seed_classroom_demo first.') from exc
        self.stdout.write(self.style.SUCCESS('PASS: workflow complete; demo writes rolled back.'))

    def _run_workflow(self):
        users = get_user_model()
        teacher = users.objects.get(username=TEACHER, role='teacher', is_active=True)
        student = users.objects.get(username=STUDENTS[0], role='student', is_active=True)
        enrollment = Enrollment.objects.select_related('group').get(
            student=student, is_active=True, group__is_active=True,
            group__course__teacher=teacher, group__course__description=MARKER, group__course__is_active=True,
        )
        lesson = Lesson.objects.get(
            module__course_id=enrollment.group.course_id, module__is_published=True,
            is_published=True, title='Переменные и функции',
        )
        teacher_client = Client(enforce_csrf_checks=True)
        student_client = Client(enforce_csrf_checks=True)
        teacher_client.force_login(teacher)
        student_client.force_login(student)

        lesson_url = f"{reverse('student_dashboard')}?lesson={lesson.pk}"
        _expect(student_client.get(lesson_url, secure=True), 200, 'Open lesson', text='def double(value):')
        self.stdout.write('PASS: student opened the published lesson and saw the material.')

        assignment = self._create_assignment(teacher_client, teacher, enrollment.group_id)
        submission = self._submit(student_client, student, assignment)
        self._review(teacher_client, student_client, submission)

    def _create_assignment(self, client, teacher, group_id):
        title = f'Демо: функция square {uuid4().hex[:8]}'
        due = timezone.localtime(timezone.now() + timedelta(days=1))
        response = _post_form(client, reverse('create_task'), {
            'task_name': title, 'description': 'Напишите функцию square(value).',
            'group': group_id, 'deadline': due.strftime('%Y-%m-%dT%H:%M'),
        }, 'Create assignment')
        _expect(response, 302, 'Create assignment')
        assignment = Assignment.objects.get(task_name=title, author=teacher, group_id=group_id)
        _expect(response, 302, 'Create assignment', location=reverse('task_detail', args=[assignment.pk]))
        return assignment

    def _submit(self, client, student, assignment):
        result_url = reverse('my_submission', args=[assignment.pk])
        solution = 'def square(value):\n    return value * value\n\nsquare(3) == 9\nsquare(-2) == 4'
        response = _post_form(
            client, reverse('submit_task', args=[assignment.pk]), {'description': solution}, 'Submit solution',
        )
        _expect(response, 302, 'Submit solution', location=result_url)
        submission = Submission.objects.get(assignment=assignment, student=student, attempt=1)
        if submission.status != Submission.Status.SUBMITTED:
            raise CommandError('Submit solution: expected submitted status.')
        _expect(client.get(result_url, secure=True), 200, 'Student result', text='Сдано')
        self.stdout.write('PASS: student submitted attempt 1 and saw Submitted.')
        return submission

    def _review(self, client, student_client, submission):
        review_url = reverse('review_submission', args=[submission.pk])
        dashboard = client.get(reverse('teacher_dashboard'), secure=True)
        _expect(dashboard, 200, 'Teacher review queue', text=review_url)
        comment = 'Функция верно вычисляет квадрат. Оба примера проверены.'
        response = _post_form(client, review_url, {
            'status': Submission.Status.ACCEPTED, 'teacher_comment': comment,
        }, 'Review submission')
        _expect(response, 302, 'Review submission',
                location=reverse('submission_list', args=[submission.assignment_id]))
        submission.refresh_from_db()
        if submission.status != Submission.Status.ACCEPTED or submission.teacher_comment != comment:
            raise CommandError('Review submission: accepted status and feedback were not saved.')
        result = student_client.get(reverse('my_submission', args=[submission.assignment_id]), secure=True)
        _expect(result, 200, 'Student result', text='Принято')
        _expect(result, 200, 'Student feedback', text=comment)
        self.stdout.write('PASS: teacher accepted the work; student saw Accepted and the comment.')
