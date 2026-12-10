from rest_framework import serializers
from .models import Module, Lesson, Material


def check_course_access(user, course):
    if not course.is_active:
        raise serializers.ValidationError('Курс неактивен.')

    if user.is_superuser or user.role in ('admin', 'manager'):
        return

    if user.role == 'teacher' and course.teacher_id == user.id:
        return

    raise serializers.ValidationError(
        'У вас нет доступа к этому курсу.'
    )


class ModuleSerializer(serializers.ModelSerializer):

    class Meta:
        model = Module
        fields = (
            'id', 'title', 'description', 'course',
            'order', 'is_published', 'created_at', 'updated_at'
        )
        read_only_fields = ('id', 'created_at', 'updated_at')

    def validate(self, attrs):
        course = attrs.get(
            'course', getattr(self.instance, 'course', None)
        )

        if course is None:
            raise serializers.ValidationError('Укажите курс.')

        if self.instance and course.id != self.instance.course_id:
            raise serializers.ValidationError(
                'Нельзя переносить модуль в другой курс.'
            )

        check_course_access(self.context['request'].user, course)

        return attrs


class LessonSerializer(serializers.ModelSerializer):

    class Meta:
        model = Lesson
        fields = (
            'id', 'title', 'description', 'module',
            'order', 'is_published', 'created_at', 'updated_at'
        )
        read_only_fields = ('id', 'created_at', 'updated_at')

    def validate(self, attrs):
        module = attrs.get(
            'module', getattr(self.instance, 'module', None)
        )

        if module is None:
            raise serializers.ValidationError('Укажите модуль.')

        if self.instance and module.id != self.instance.module_id:
            raise serializers.ValidationError(
                'Нельзя переносить урок в другой модуль.'
            )

        check_course_access(
            self.context['request'].user, module.course
        )

        return attrs


class MaterialSerializer(serializers.ModelSerializer):

    class Meta:
        model = Material
        fields = (
            'id', 'title', 'lesson', 'content', 'external_url',
            'order', 'is_published', 'created_at', 'updated_at'
        )
        read_only_fields = ('id', 'created_at', 'updated_at')

    def validate(self, attrs):
        lesson = attrs.get(
            'lesson', getattr(self.instance, 'lesson', None)
        )

        if lesson is None:
            raise serializers.ValidationError('Укажите урок.')

        if self.instance and lesson.id != self.instance.lesson_id:
            raise serializers.ValidationError(
                'Нельзя переносить материал в другой урок.'
            )

        check_course_access(
            self.context['request'].user, lesson.module.course
        )

        content = attrs.get(
            'content', getattr(self.instance, 'content', '')
        )

        external_url = attrs.get(
            'external_url', getattr(self.instance, 'external_url', '')
        )

        is_published = attrs.get(
            'is_published',
            getattr(self.instance, 'is_published', False)
        )

        if is_published and not content.strip() and not external_url.strip():
            raise serializers.ValidationError(
                'Нельзя опубликовать пустой материал.'
            )

        return attrs