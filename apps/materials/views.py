from django.db import transaction

from rest_framework.generics import (
    ListCreateAPIView,
    RetrieveUpdateAPIView
)

from apps.courses.views import get_available_courses
from apps.audit.services import log_action

from .permissions import MaterialPermission
from .models import Module, Lesson, Material
from .serializers import (
    ModuleSerializer,
    LessonSerializer,
    MaterialSerializer
)


def get_available_modules(user):
    courses = get_available_courses(user)

    modules = Module.objects.filter(
        course__in=courses
    ).select_related('course')

    if user.role == 'student' and not user.is_superuser:
        modules = modules.filter(is_published=True)

    return modules


def get_available_lessons(user):
    modules = get_available_modules(user)

    lessons = Lesson.objects.filter(
        module__in=modules
    ).select_related('module', 'module__course')

    if user.role == 'student' and not user.is_superuser:
        lessons = lessons.filter(is_published=True)

    return lessons


def get_available_materials(user):
    lessons = get_available_lessons(user)

    materials = Material.objects.filter(
        lesson__in=lessons
    ).select_related(
        'lesson',
        'lesson__module',
        'lesson__module__course'
    )

    if user.role == 'student' and not user.is_superuser:
        materials = materials.filter(is_published=True)

    return materials


class ContentAuditMixin:

    @transaction.atomic
    def perform_create(self, serializer):
        obj = serializer.save()

        log_action(
            actor=self.request.user,
            action=f'{obj._meta.model_name}_created',
            target_type=obj.__class__.__name__,
            target_id=obj.id,
            details={
                'is_published': obj.is_published
            }
        )

    @transaction.atomic
    def perform_update(self, serializer):
        old_published = serializer.instance.is_published

        obj = serializer.save()

        log_action(
            actor=self.request.user,
            action=f'{obj._meta.model_name}_updated',
            target_type=obj.__class__.__name__,
            target_id=obj.id,
            details={
                'old_is_published': old_published,
                'is_published': obj.is_published
            }
        )


class ModuleListView(ContentAuditMixin, ListCreateAPIView):
    serializer_class = ModuleSerializer
    permission_classes = [MaterialPermission]

    def get_queryset(self):
        return get_available_modules(self.request.user)


class ModuleDetailView(ContentAuditMixin, RetrieveUpdateAPIView):
    serializer_class = ModuleSerializer
    permission_classes = [MaterialPermission]
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_queryset(self):
        return get_available_modules(self.request.user)


class LessonListView(ContentAuditMixin, ListCreateAPIView):
    serializer_class = LessonSerializer
    permission_classes = [MaterialPermission]

    def get_queryset(self):
        return get_available_lessons(self.request.user)


class LessonDetailView(ContentAuditMixin, RetrieveUpdateAPIView):
    serializer_class = LessonSerializer
    permission_classes = [MaterialPermission]
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_queryset(self):
        return get_available_lessons(self.request.user)


class MaterialListView(ContentAuditMixin, ListCreateAPIView):
    serializer_class = MaterialSerializer
    permission_classes = [MaterialPermission]

    def get_queryset(self):
        return get_available_materials(self.request.user)


class MaterialDetailView(ContentAuditMixin, RetrieveUpdateAPIView):
    serializer_class = MaterialSerializer
    permission_classes = [MaterialPermission]
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_queryset(self):
        return get_available_materials(self.request.user)