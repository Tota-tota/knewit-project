from datetime import date, datetime, time, timedelta

from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Case, OuterRef, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponseBadRequest, HttpResponseNotAllowed
from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.assignments.models import Assignment, Submission
from apps.assignments.views import _student_assignments
from apps.classroom.models import LessonRecording, LiveSession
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


def _dashboard_filters(params):
    filters = {}
    for key in ('course', 'group', 'lesson'):
        value = params.get(key)
        if value is None:
            continue
        if not value.isascii() or not value.isdecimal() or len(value) > 18:
            raise Http404
        filters[key] = value
    return filters


def _filter_learning_dashboard(filters, courses, groups, lessons, sessions, assignments):
    selected_lesson = None
    if 'group' in filters:
        selected_group = get_object_or_404(groups, pk=filters['group'])
        groups = groups.filter(pk=selected_group.pk)
        courses = courses.filter(pk=selected_group.course_id)
        sessions = sessions.filter(group=selected_group)
        assignments = assignments.filter(group=selected_group)
    if 'course' in filters:
        courses = courses.filter(pk=filters['course'])
    if 'lesson' in filters:
        selected_lesson = get_object_or_404(lessons.filter(module__course__in=courses), pk=filters['lesson'])
        courses = courses.filter(pk=selected_lesson.module.course_id)
        sessions = sessions.filter(lesson=selected_lesson)
    if filters:
        selected_course = get_object_or_404(courses)
        groups = groups.filter(course=selected_course)
        assignments = assignments.filter(group__course=selected_course)
        sessions = sessions.filter(group__course=selected_course)
    return courses, groups, sessions, assignments, selected_lesson


def _latest_dashboard_submissions(user, assignments):
    submissions = Submission.objects.filter(
        student=user, assignment__in=assignments,
    ).order_by('assignment_id', '-attempt').distinct('assignment_id')
    return {submission.assignment_id: submission for submission in submissions}


def _learning_overview(courses, groups, sessions, assignments, latest, teacher):
    pending_reviews = Submission.objects.filter(
        assignment__in=assignments, status=Submission.Status.SUBMITTED,
    ) if teacher else Submission.objects.none()
    dashboard_assignments = assignments.filter(deadline__gte=timezone.now()).order_by('deadline', 'pk')[:5]
    dashboard_assignment_rows = [
        (assignment, latest.get(assignment.pk)) for assignment in dashboard_assignments
    ]
    active_first = Case(When(status=LiveSession.Status.ACTIVE, then=Value(0)), default=Value(1))
    dashboard_sessions = sessions.exclude(
        status=LiveSession.Status.ENDED,
    ).select_related('group', 'lesson').order_by(active_first, '-created_at', '-pk')[:5]
    recordings = LessonRecording.objects.filter(
        session__in=sessions, status=LessonRecording.Status.READY,
    )
    overview = {
        'course_count': courses.count(),
        'group_count': groups.count(),
        'assignment_count': assignments.count(),
        'pending_review_count': pending_reviews.count(),
        'recording_count': recordings.count(),
    }
    return {
        'overview': overview,
        'dashboard_sessions': dashboard_sessions,
        'dashboard_assignment_rows': dashboard_assignment_rows,
        'dashboard_recordings': recordings.select_related('session__lesson', 'session__group')
        .order_by('-created_at', '-pk')[:5],
    }


def learning_dashboard(request, teacher):
    user = request.user
    lessons = get_available_lessons(user)
    overview_sessions = sessions_for_user(user)
    overview_assignments = Assignment.objects.filter(author=user) if teacher else _student_assignments(user)
    courses, groups, sessions, assignments, selected_lesson = _filter_learning_dashboard(
        _dashboard_filters(request.GET), get_available_courses(user), get_available_groups(user),
        lessons, overview_sessions, overview_assignments,
    )
    latest = {} if teacher else _latest_dashboard_submissions(user, overview_assignments)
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
        **_learning_overview(courses, groups, overview_sessions, overview_assignments, latest, teacher),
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

def _manager_week_bounds(week):
    selected_date = timezone.localdate()
    if week:
        try:
            selected_date = date.fromisoformat(week)
            if selected_date.isoformat() != week:
                raise ValueError
        except ValueError as exc:
            raise ValueError('Выберите дату в формате ГГГГ-ММ-ДД.') from exc
    try:
        monday = selected_date - timedelta(days=selected_date.weekday())
        return monday, monday + timedelta(days=7)
    except OverflowError as exc:
        raise ValueError('Дата выходит за пределы календаря.') from exc


def _manager_filter_ids(params):
    ids = params.get('teacher', ''), params.get('group', '')
    for value in ids:
        if value and (not value.isascii() or not value.isdecimal() or len(value) > 18):
            raise ValueError('Выберите преподавателя и группу из списка.')
    return ids


@login_required
def manager_dashboard(request):
    if request.user.role != "manager":
        raise PermissionDenied

    try:
        monday, next_monday = _manager_week_bounds(request.GET.get('week'))
        teacher_id, group_id = _manager_filter_ids(request.GET)
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))

    sessions = LiveSession.objects.all()
    teachers = get_user_model().objects.filter(hosted_live_sessions__isnull=False).distinct()
    groups = get_available_groups(request.user).filter(live_sessions__isnull=False).distinct()
    recording_status = LessonRecording.objects.filter(session=OuterRef('pk')).order_by('-created_at', '-pk')
    start = timezone.make_aware(datetime.combine(monday, time.min))
    end = timezone.make_aware(datetime.combine(next_monday, time.min))
    sessions = sessions.select_related('teacher', 'group', 'lesson').annotate(
        display_at=Coalesce('started_at', 'created_at'),
        recording_status=Subquery(recording_status.values('status')[:1]),
    ).filter(display_at__gte=start, display_at__lt=end).order_by('display_at', 'pk')
    if teacher_id:
        sessions = sessions.filter(teacher_id=teacher_id)
    if group_id:
        sessions = sessions.filter(group_id=group_id)

    calendar = {monday + timedelta(days=offset): [] for offset in range(7)}
    counts = dict.fromkeys(LiveSession.Status.values, 0)
    recording_labels = dict(LessonRecording.Status.choices)
    for session in sessions:
        counts[session.status] += 1
        session.recording_label = recording_labels.get(session.recording_status, '—')
        if session.started_at:
            calendar[timezone.localdate(session.started_at)].append(session)

    return render(request, 'dashboard/manager.html', {
        'week': monday,
        'week_end': next_monday - timedelta(days=1),
        'calendar': calendar,
        'teachers': teachers.order_by('last_name', 'first_name', 'username'),
        'groups': groups.order_by('name', 'pk'),
        'teacher_id': teacher_id,
        'group_id': group_id,
        'counts': counts,
        'sessions': sessions,
    })


def logout_view(request):
    if request.method == "POST":
        logout(request)
        return redirect("login")
    return HttpResponseNotAllowed(["POST"])
