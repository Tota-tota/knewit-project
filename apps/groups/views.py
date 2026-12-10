from rest_framework.generics import ListCreateAPIView, RetrieveAPIView
from .permissions import GroupPermission
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from .serializers import GroupStudentSerializer
from django.db import transaction
from apps.audit.models import AuditLog
from apps.audit.services import log_action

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

    @transaction.atomic
    def perform_create(self, serializer):
        group = serializer.save()

        log_action(
            actor=self.request.user,
            action=AuditLog.Action.GROUP_CREATED,
            target_type='Group',
            target_id=group.id,
            details={
                'course_id': group.course_id
            }
        )


class GroupDetailView(RetrieveAPIView):
    serializer_class = GroupSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return get_available_groups(self.request.user)



class EnrollmentCreateView(APIView):
    permission_classes = [GroupPermission]

    @transaction.atomic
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

        action = None

        if created:
            action = AuditLog.Action.STUDENT_ENROLLED

        elif not enrollment.is_active:
            enrollment.is_active = True
            enrollment.save(update_fields=['is_active'])
            action = AuditLog.Action.ENROLLMENT_RESTORED

        if action:
            log_action(
                actor=request.user,
                action=action,
                target_type='Enrollment',
                target_id=enrollment.id,
                details={
                    'group_id': group.id,
                    'student_id': enrollment.student_id
                }
            )

        return Response(
            EnrollmentSerializer(enrollment).data,
            status=status.HTTP_201_CREATED if created
            else status.HTTP_200_OK
        )


class EnrollmentDeactivateView(APIView):
    permission_classes = [GroupPermission]

    @transaction.atomic
    def delete(self, request, pk, student_id):
        group = get_object_or_404(
            get_available_groups(request.user),
            pk=pk
        )

        enrollment = get_object_or_404(
            Enrollment.objects.select_for_update(),
            group=group,
            student_id=student_id
        )

        if enrollment.is_active:
            enrollment.is_active = False
            enrollment.save(update_fields=['is_active'])

            log_action(
                actor=request.user,
                action=AuditLog.Action.STUDENT_REMOVED,
                target_type='Enrollment',
                target_id=enrollment.id,
                details={
                    'group_id': group.id,
                    'student_id': student_id
                }
            )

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
