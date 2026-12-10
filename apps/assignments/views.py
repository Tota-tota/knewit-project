from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F
from django.db.models.deletion import ProtectedError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from .forms import AssignmentForm, ReviewForm, SubmissionForm
from .models import Assignment, Submission


def _student_assignments(user):
    return Assignment.objects.select_related('group__course').filter(
        group__isnull=False,
        group__is_active=True,
        group__course__is_active=True,
        group__course__teacher_id=F('author_id'),
        group__enrollments__student=user,
        group__enrollments__is_active=True,
    )


@login_required
def task_list(request):
    if request.user.role != "teacher":
        raise PermissionDenied
    tasks = Assignment.objects.filter(author = request.user)
    return render(request, "assignments/assignment_list.html", {"tasks": tasks})


@login_required
def task_detail(request, task_id):
    if request.user.role != "teacher":
        raise PermissionDenied
    task = get_object_or_404(Assignment, id = task_id, author = request.user)
    return render(request, 'assignments/assignment_detail.html', {'task': task})


@login_required
def create_task(request):
    if request.user.role != "teacher":
        raise PermissionDenied
    if request.method == 'POST':
        form = AssignmentForm(request.POST, teacher=request.user)
        if form.is_valid():
            task = form.save(commit = False)
            task.author = request.user
            task.save()
            return redirect('task_detail', task.id)
    else:
        form = AssignmentForm(teacher=request.user)
    return render(request, 'assignments/assignment_form.html', {'form': form})


@login_required
def update_task(request, task_id):
    if request.user.role != "teacher":
        raise PermissionDenied
    task = get_object_or_404(Assignment, id=task_id, author = request.user)
    if request.method == "POST":
        form = AssignmentForm(request.POST, instance=task, teacher=request.user)
        if form.is_valid():
            form.save()
            return redirect('task_detail', task.id)
    else:
        form = AssignmentForm(instance=task, teacher=request.user)
    return render(request, 'assignments/assignment_form.html', {'form': form, 'task': task})


@login_required
def delete_task(request, task_id):
    if request.user.role != 'teacher':
        raise PermissionDenied
    task = get_object_or_404(Assignment, id=task_id, author = request.user)
    if request.method == 'POST':
        try:
            task.delete()
        except ProtectedError:
            messages.error(request, 'Нельзя удалить задание с сохранённой историей попыток.')
            return redirect('task_detail', task.id)
        return redirect('task_list')
    return render(request, 'assignments/assignment_delete.html',{'task': task})


@login_required
def submission_list(request, task_id):
    if request.user.role != 'teacher':
        raise PermissionDenied
    task = get_object_or_404(Assignment, id=task_id, author=request.user)
    submissions = task.submissions.select_related('student')
    return render(request, 'assignments/review_list.html', {'task': task, 'submissions': submissions})


@login_required
def review_submission(request, submission_id):
    if request.user.role != 'teacher':
        raise PermissionDenied
    if request.method == 'POST':
        with transaction.atomic():
            submission_ref = get_object_or_404(
                Submission.objects.only('assignment_id'),
                id=submission_id,
                assignment__author=request.user,
            )
            Assignment.objects.select_for_update().get(
                id=submission_ref.assignment_id,
                author=request.user,
            )
            submission = get_object_or_404(
                Submission.objects.select_for_update().select_related('assignment', 'student'),
                id=submission_id,
                assignment__author=request.user,
            )
            form = ReviewForm(request.POST, instance=submission)
            if form.is_valid():
                newer_exists = Submission.objects.filter(
                    assignment=submission.assignment,
                    student=submission.student,
                    attempt__gt=submission.attempt,
                ).exists()
                if form.cleaned_data['status'] == Submission.Status.ACCEPTED and newer_exists:
                    form.add_error('status', 'Нельзя принять устаревшую попытку: уже есть более новая.')
                else:
                    form.save()
                    return redirect('submission_list', submission.assignment_id)
    else:
        submission = get_object_or_404(
            Submission.objects.select_related('assignment', 'student'),
            id=submission_id,
            assignment__author=request.user,
        )
        form = ReviewForm(instance=submission)
    return render(request, 'assignments/review_form.html', {'form': form, 'submission': submission})


@login_required
def submit_task(request, task_id):
    if request.user.role != 'student':
        raise PermissionDenied
    if request.method == 'POST':
        form = SubmissionForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                task = get_object_or_404(Assignment.objects.select_for_update(), id=task_id)
                get_object_or_404(_student_assignments(request.user), id=task.id)
                last = Submission.objects.filter(
                    assignment=task,
                    student=request.user,
                ).order_by('-attempt').first()
                if last and last.status == Submission.Status.ACCEPTED:
                    messages.error(request, 'Задание уже принято, повторная сдача не нужна')
                    return redirect('my_submission', task.id)
                submission = form.save(commit=False)
                submission.assignment = task
                submission.student = request.user
                submission.attempt = last.attempt + 1 if last else 1
                submission.save()
            return redirect('my_submission', task.id)
        task = get_object_or_404(_student_assignments(request.user), id=task_id)
        last = Submission.objects.filter(assignment=task, student=request.user).order_by('-attempt').first()
    else:
        task = get_object_or_404(_student_assignments(request.user), id=task_id)
        last = Submission.objects.filter(assignment=task, student=request.user).order_by('-attempt').first()
        form = SubmissionForm()
    return render(request, 'assignments/submission_form.html', {'form': form, 'task': task, 'last': last})


@login_required
def my_submission(request, task_id):
    if request.user.role != 'student':
        raise PermissionDenied
    task = get_object_or_404(_student_assignments(request.user), id=task_id)
    submissions = list(Submission.objects.filter(assignment=task, student=request.user).order_by('attempt'))
    if not submissions:
        raise Http404
    return render(request, 'assignments/submission_detail.html', {
        'task': task,
        'submissions': submissions,
        'submission': submissions[-1],
    })
