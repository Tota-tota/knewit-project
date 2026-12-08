from rest_framework import serializers
from .models import Group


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