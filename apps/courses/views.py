from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated

from .models import Course
from .serializers import CourseSerializer


def get_available_courses(user):
    courses = Course.objects.select_related('teacher')

    if user.is_superuser or user.role in ('admin', 'manager'):
        return courses

    if user.role == 'teacher':
        return courses.filter(
            teacher=user,
            is_active=True
        )

    if user.role == 'student':
        return courses.filter(
            is_active=True,
            groups__is_active=True,
            groups__enrollments__student=user,
            groups__enrollments__is_active=True
        ).distinct()

    return courses.none()


class CourseListView(ListAPIView):
    serializer_class = CourseSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return get_available_courses(self.request.user)


class CourseDetailView(RetrieveAPIView):
    serializer_class = CourseSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return get_available_courses(self.request.user)