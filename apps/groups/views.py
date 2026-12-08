from rest_framework.generics import ListCreateAPIView, RetrieveAPIView
from .permissions import GroupPermission
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from .serializers import GroupStudentSerializer

from .models import Enrollment
from .serializers import EnrollmentSerializer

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


class GroupListView(ListCreateAPIView):
    serializer_class = GroupSerializer
    permission_classes = [GroupPermission]

    def get_queryset(self):
        return get_available_groups(self.request.user)


class GroupDetailView(RetrieveAPIView):
    serializer_class = GroupSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return get_available_groups(self.request.user)



class EnrollmentCreateView(APIView):
    permission_classes = [GroupPermission]

    def post(self, request, pk):
        group = get_object_or_404(
            get_available_groups(request.user),
            pk=pk,
            is_active=True,
            course__is_active=True
        )

        serializer = EnrollmentSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)

        enrollment, created = Enrollment.objects.get_or_create(
            group=group,
            student=serializer.validated_data['student']
        )

        if not enrollment.is_active:
            enrollment.is_active = True
            enrollment.save(update_fields=['is_active'])

        return Response(
            EnrollmentSerializer(enrollment).data,
            status=status.HTTP_201_CREATED if created
            else status.HTTP_200_OK
        )


class EnrollmentDeactivateView(APIView):
    permission_classes = [GroupPermission]

    def delete(self, request, pk, student_id):
        group = get_object_or_404(
            get_available_groups(request.user),
            pk=pk
        )

        enrollment = get_object_or_404(
            Enrollment,
            group=group,
            student_id=student_id
        )

        enrollment.is_active = False
        enrollment.save(update_fields=['is_active'])

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )



class GroupStudentsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        user = request.user

        if not (
            user.is_superuser or
            user.role in ('admin', 'manager', 'teacher')
        ):
            raise PermissionDenied()

        group = get_object_or_404(
            get_available_groups(user),
            pk=pk
        )

        enrollments = Enrollment.objects.filter(
            group=group,
            is_active=True,
            student__is_active=True,
            student__role='student'
        ).select_related('student')

        serializer = GroupStudentSerializer(
            enrollments,
            many=True
        )

        return Response(serializer.data)