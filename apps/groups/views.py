from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated

from .models import Group
from .serializers import GroupSerializer


def get_available_groups(user):
    groups = Group.objects.select_related(
        'course', 'course__teacher'
    )

    if user.is_superuser or user.role in ('admin', 'manager'):
        return groups

    groups = groups.filter(
        is_active=True,
        course__is_active=True
    )

    if user.role == 'teacher':
        return groups.filter(course__teacher=user)

    if user.role == 'student':
        return groups.filter(
            enrollments__student=user,
            enrollments__is_active=True
        ).distinct()

    return groups.none()


class GroupListView(ListAPIView):
    serializer_class = GroupSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return get_available_groups(self.request.user)


class GroupDetailView(RetrieveAPIView):
    serializer_class = GroupSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return get_available_groups(self.request.user)