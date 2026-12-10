from rest_framework import serializers
from .models import Group, Enrollment
from django.contrib.auth import get_user_model

User = get_user_model()

class GroupSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(
        source='course.title',
        read_only=True
    )

    teacher = serializers.CharField(
        source='course.teacher.username',
        read_only=True
    )

    class Meta:
        model = Group
        fields = (
            'id',
            'name',
            'course',
            'course_title',
            'teacher',
            'is_active'
        )

    def validate_course(self, course):
        user = self.context['request'].user

        if not course.is_active:
            raise serializers.ValidationError(
                'Курс неактивен.'
            )

        if user.is_superuser or user.role in ('admin', 'manager'):
            return course

        if user.role == 'teacher' and course.teacher_id == user.id:
            return course

        raise serializers.ValidationError(
            'У вас нет доступа к этому курсу.'
        )


class EnrollmentSerializer(serializers.ModelSerializer):
    student = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(
            role='student',
            is_active=True
        )
    )

    class Meta:
        model = Enrollment
        fields = (
            'id',
            'group',
            'student',
            'is_active',
            'enrolled_at'
        )

        read_only_fields = (
            'id',
            'group',
            'is_active',
            'enrolled_at'
        )

        validators = []


class GroupStudentSerializer(serializers.ModelSerializer):
    username = serializers.CharField(
        source='student.username',
        read_only=True
    )

    first_name = serializers.CharField(
        source='student.first_name',
        read_only=True
    )

    last_name = serializers.CharField(
        source='student.last_name',
        read_only=True
    )

    class Meta:
        model = Enrollment
        fields = (
            'id',
            'student',
            'username',
            'first_name',
            'last_name',
            'enrolled_at'
        )
        read_only_fields = fields