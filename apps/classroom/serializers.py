from rest_framework import serializers

from .models import LessonNotes, LessonRecording, LiveSession, SessionParticipant


class LiveSessionSerializer(serializers.ModelSerializer):
    lesson_title = serializers.CharField(source='lesson.title', read_only=True)
    group_name = serializers.CharField(source='group.name', read_only=True)

    class Meta:
        model = LiveSession
        fields = [
            'id', 'lesson', 'lesson_title', 'group', 'group_name', 'teacher',
            'room_name', 'status', 'started_at', 'ended_at', 'created_at',
        ]
        read_only_fields = ['teacher', 'room_name', 'status', 'started_at', 'ended_at', 'created_at']

    def validate(self, attrs):
        lesson = attrs.get('lesson')
        group = attrs.get('group')
        teacher = self.context['request'].user
        if lesson.module.course_id != group.course_id:
            raise serializers.ValidationError('Урок и группа относятся к разным курсам.')
        if group.course.teacher_id != teacher.id:
            raise serializers.ValidationError('Нельзя создать занятие для чужого курса.')
        if not group.is_active or not group.course.is_active:
            raise serializers.ValidationError('Курс и группа должны быть активны.')
        return attrs


class LessonNotesSerializer(serializers.ModelSerializer):
    class Meta:
        model = LessonNotes
        fields = ['content', 'version', 'saved_at']
        read_only_fields = ['saved_at']


class LessonRecordingSerializer(serializers.ModelSerializer):
    class Meta:
        model = LessonRecording
        fields = ['id', 'status', 'size_bytes', 'duration_seconds', 'created_at', 'error']


class SessionParticipantSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = SessionParticipant
        fields = ['user', 'username', 'first_joined_at', 'last_joined_at', 'left_at', 'status']
