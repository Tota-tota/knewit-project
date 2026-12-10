from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connections
from django.test import Client, TransactionTestCase
from django.urls import reverse

from apps.courses.models import Course
from apps.groups.models import Enrollment, Group

from .models import Assignment, Submission


class ConcurrentReviewTests(TransactionTestCase):
    def test_accept_and_resubmit_are_serialized(self):
        user_model = get_user_model()
        teacher = user_model.objects.create(username='race-teacher', role='teacher')
        student = user_model.objects.create(username='race-student', role='student')
        course = Course.objects.create(title='Concurrency', teacher=teacher)
        group = Group.objects.create(name='Pilot', course=course)
        Enrollment.objects.create(group=group, student=student)
        assignment = Assignment.objects.create(task_name='Exercise', group=group, author=teacher)
        first = Submission.objects.create(
            assignment=assignment, student=student, description='print(1)',
            status=Submission.Status.NEEDS_REVISION, teacher_comment='Revise',
        )
        barrier = Barrier(2)

        def post(user, route, pk, data):
            close_old_connections()
            try:
                client = Client()
                client.force_login(user)
                with connections['default'].cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()')
                    backend_pid = cursor.fetchone()[0]
                barrier.wait(timeout=10)
                return backend_pid, client.post(reverse(route, args=[pk]), data).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            review = pool.submit(post, teacher, 'review_submission', first.pk, {
                'status': Submission.Status.ACCEPTED, 'teacher_comment': 'Accepted',
            })
            submit = pool.submit(post, student, 'submit_task', assignment.pk, {'description': 'print(2)'})
            review_pid, review_status = review.result(timeout=20)
            submit_pid, submit_status = submit.result(timeout=20)

        self.assertNotEqual(review_pid, submit_pid)
        self.assertEqual(submit_status, 302)
        first.refresh_from_db()
        if review_status == 302:
            self.assertEqual(first.status, Submission.Status.ACCEPTED)
            self.assertEqual(assignment.submissions.count(), 1)
        else:
            self.assertEqual(review_status, 200)
            self.assertEqual(first.teacher_comment, 'Revise')
            self.assertEqual(assignment.submissions.get(attempt=2).description, 'print(2)')
