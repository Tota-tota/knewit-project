from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed
from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from apps.assignments.models import Assignment, Submission
from apps.assignments.views import _student_assignments
from apps.classroom.models import LiveSession
from apps.classroom.services import sessions_for_user
from apps.courses.views import get_available_courses
from apps.groups.views import get_available_groups
from apps.materials.views import get_available_lessons, get_available_materials, get_available_modules

ROLE_DASHBOARDS = {
    "teacher": "teacher_dashboard",
    "student": "student_dashboard",
    "manager": "manager_dashboard",
}

def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")
        user = authenticate(request,username=username,password=password)
        if user != None:
            login(request,user)
            if user.role in ROLE_DASHBOARDS:
                return redirect(ROLE_DASHBOARDS[user.role])
            messages.error(request, "Кабинет для этой роли пока не готов")
        else:
            messages.error(request, "Неверное имя пользователя или пароль")
    return render(request, "accounts/login.html")

@login_required
def teacher_dashboard(request):
    if not request.user.role == "teacher":
        raise PermissionDenied
    return learning_dashboard(request, teacher=True)

@login_required
def student_dashboard(request):
    if not request.user.role == "student":
        raise PermissionDenied
    return learning_dashboard(request, teacher=False)


def learning_dashboard(request, teacher):
    user = request.user
    courses = get_available_courses(user)
    groups = get_available_groups(user)
    lessons = get_available_lessons(user)
    sessions = sessions_for_user(user)
    assignments = Assignment.objects.filter(author=user) if teacher else _student_assignments(user)
    selected_course = selected_group = selected_lesson = None
    for key in ('course', 'group', 'lesson'):
        value = request.GET.get(key)
        if value is not None and (not value.isascii() or not value.isdecimal() or len(value) > 18):
            from django.http import Http404
            raise Http404
    if 'group' in request.GET:
        selected_group = get_object_or_404(groups, pk=request.GET['group'])
        groups = groups.filter(pk=selected_group.pk)
        courses = courses.filter(pk=selected_group.course_id)
        sessions = sessions.filter(group=selected_group)
        assignments = assignments.filter(group=selected_group)
    if 'course' in request.GET:
        courses = courses.filter(pk=request.GET['course'])
    if 'lesson' in request.GET:
        selected_lesson = get_object_or_404(lessons.filter(module__course__in=courses), pk=request.GET['lesson'])
        courses = courses.filter(pk=selected_lesson.module.course_id)
        sessions = sessions.filter(lesson=selected_lesson)
    if any(key in request.GET for key in ('course', 'group', 'lesson')):
        selected_course = get_object_or_404(courses)
        groups = groups.filter(course=selected_course)
        assignments = assignments.filter(group__course=selected_course)
        sessions = sessions.filter(group__course=selected_course)
    latest = {}
    if not teacher:
        for submission in Submission.objects.filter(student=user, assignment__in=assignments).order_by('attempt'):
            latest[submission.assignment_id] = submission
    return render(request, 'dashboard/teacher.html' if teacher else 'dashboard/student.html', {
        'teaching': teacher,
        'courses': courses,
        'groups': groups.prefetch_related('enrollments__student') if teacher else groups,
        'modules': get_available_modules(user).filter(course__in=courses),
        'lessons': lessons.filter(module__course__in=courses),
        'materials': get_available_materials(user).filter(lesson=selected_lesson) if selected_lesson else [],
        'lesson': selected_lesson,
        'sessions': sessions.select_related('group', 'lesson'),
        'assignment_rows': [(assignment, latest.get(assignment.pk)) for assignment in assignments.select_related('group')],
        'reviews': Submission.objects.filter(
            assignment__in=assignments, status=Submission.Status.SUBMITTED,
        ).select_related('assignment', 'student') if teacher else [],
    })


@login_required
@require_POST
def classroom_schedule(request, lesson_id):
    if request.user.role != 'teacher':
        raise PermissionDenied
    lesson = get_object_or_404(get_available_lessons(request.user), pk=lesson_id)
    group_id = request.POST.get('group', '')
    if not group_id.isascii() or not group_id.isdecimal() or len(group_id) > 18:
        from django.http import Http404
        raise Http404
    group = get_object_or_404(
        get_available_groups(request.user), pk=group_id, course_id=lesson.module.course_id,
        course__teacher=request.user, course__is_active=True, is_active=True,
    )
    from django.db import transaction
    from apps.audit.models import AuditLog
    from apps.groups.models import Group

    with transaction.atomic():
        Group.objects.select_for_update().get(pk=group.pk)
        session = LiveSession.objects.filter(lesson=lesson, group=group, teacher=request.user).exclude(
            status=LiveSession.Status.ENDED,
        ).first()
        if session is None:
            session = LiveSession.objects.create(lesson=lesson, group=group, teacher=request.user)
            AuditLog.objects.create(actor=request.user, action=AuditLog.Action.SESSION_CREATED,
                                    target_type='LiveSession', target_id=session.pk)
    return redirect('classroom:session-room', pk=session.pk)

@login_required
def manager_dashboard(request):
    if not request.user.role == "manager":
        raise PermissionDenied
    return render(request, "dashboard/manager.html")


def logout_view(request):
    if request.method == "POST":
        logout(request)
        return redirect("login")
    return HttpResponseNotAllowed(["POST"])
