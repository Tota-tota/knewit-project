from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from .forms import AssignmentForm, ReviewForm, SubmissionForm
from .models import Assignment, Submission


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
        form = AssignmentForm(request.POST)
        if form.is_valid():
            task = form.save(commit = False)
            task.author = request.user
            task.save()
            return redirect('task_detail', task.id)
    else:
        form = AssignmentForm()
    return render(request, 'assignments/assignment_form.html', {'form': form})


@login_required
def update_task(request, task_id):
    if request.user.role != "teacher":
        raise PermissionDenied
    task = get_object_or_404(Assignment, id=task_id, author = request.user)
    if request.method == "POST":
        form = AssignmentForm(request.POST, instance=task)
        if form.is_valid():
            form.save()
            return redirect('task_detail', task.id)
    else:
        form = AssignmentForm(instance=task)
    return render(request, 'assignments/assignment_form.html', {'form': form, 'task': task})


@login_required
def delete_task(request, task_id):
    if request.user.role != 'teacher':
        raise PermissionDenied
    task = get_object_or_404(Assignment, id=task_id, author = request.user)
    if request.method == 'POST':
        task.delete()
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
    submission = get_object_or_404(
        Submission.objects.select_related('assignment', 'student'),
        id=submission_id,
        assignment__author=request.user,
    )
    if request.method == 'POST':
        form = ReviewForm(request.POST, instance=submission)
        if form.is_valid():
            form.save()
            return redirect('submission_list', submission.assignment_id)
    else:
        form = ReviewForm(instance=submission)
    return render(request, 'assignments/review_form.html', {'form': form, 'submission': submission})


@login_required
def submit_task(request, task_id):
    if request.user.role != 'student':
        raise PermissionDenied
    # shortcut: нет Course/зачисления — сейчас любой student видит любое задание; заменить после Жанболата
    task = get_object_or_404(Assignment, id=task_id)
    last = Submission.objects.filter(assignment=task, student=request.user).order_by('-attempt').first()
    # правило до решения тимлида: после «Принято» новые попытки не принимаются
    if last and last.status == Submission.Status.ACCEPTED:
        messages.error(request, 'Задание уже принято, повторная сдача не нужна')
        return redirect('my_submission', task.id)
    if request.method == 'POST':
        form = SubmissionForm(request.POST)
        if form.is_valid():
            submission = form.save(commit=False)
            submission.assignment = task
            submission.student = request.user
            submission.attempt = last.attempt + 1 if last else 1
            try:
                with transaction.atomic():
                    submission.save()
            except IntegrityError:  # двойной клик: попытка с этим номером уже сохранена
                messages.error(request, 'Эта попытка уже отправлена')
            return redirect('my_submission', task.id)
    else:
        form = SubmissionForm()
    return render(request, 'assignments/submission_form.html', {'form': form, 'task': task, 'last': last})


@login_required
def my_submission(request, task_id):
    if request.user.role != 'student':
        raise PermissionDenied
    submissions = list(Submission.objects.filter(assignment_id=task_id, student=request.user).order_by('attempt'))
    if not submissions:
        raise Http404
    return render(request, 'assignments/submission_detail.html', {
        'task': submissions[0].assignment,
        'submissions': submissions,
        'submission': submissions[-1],
    })
