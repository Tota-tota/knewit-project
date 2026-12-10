import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


def default_room_name():
    return f'knewit-{uuid.uuid4().hex}'


class LiveSession(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = 'scheduled', 'Запланировано'
        ACTIVE = 'active', 'Идёт'
        ENDED = 'ended', 'Завершено'

    lesson = models.ForeignKey('materials.Lesson', on_delete=models.PROTECT, related_name='live_sessions')
    group = models.ForeignKey('groups.Group', on_delete=models.PROTECT, related_name='live_sessions')
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='hosted_live_sessions',
        limit_choices_to={'role': 'teacher'},
    )
    room_name = models.CharField(max_length=128, unique=True, default=default_room_name, editable=False)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SCHEDULED, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    recording_enabled = models.BooleanField(default=False)
    ended_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['status'],
                condition=Q(status='active'),
                name='one_active_live_session',
            ),
        ]

    @property
    def course_id(self):
        return self.lesson.module.course_id

    def clean(self):
        super().clean()
        if not self.lesson_id or not self.group_id or not self.teacher_id:
            return
        lesson_course_id = self.lesson.module.course_id
        if lesson_course_id != self.group.course_id:
            raise ValidationError('Урок и группа должны относиться к одному курсу.')
        if self.group.course.teacher_id != self.teacher_id:
            raise ValidationError('Преподаватель должен владеть курсом группы.')
        if not self.group.is_active or not self.group.course.is_active:
            raise ValidationError('Курс и группа должны быть активны.')

    def __str__(self):
        return f'{self.lesson} — {self.group} ({self.get_status_display()})'


class LessonNotes(models.Model):
    session = models.OneToOneField(LiveSession, on_delete=models.PROTECT, related_name='notes')
    content = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=0)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='lesson_notes')
    saved_at = models.DateTimeField(auto_now=True)


class LessonRecording(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Ожидает'
        RECORDING = 'recording', 'Записывается'
        PROCESSING = 'processing', 'Обрабатывается'
        READY = 'ready', 'Готово'
        FAILED = 'failed', 'Ошибка'

    session = models.ForeignKey(LiveSession, on_delete=models.PROTECT, related_name='recordings')
    egress_id = models.CharField(max_length=128, unique=True, null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    file_key = models.CharField(max_length=500, blank=True)
    size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    error = models.TextField(blank=True)


class SessionParticipant(models.Model):
    class Status(models.TextChoices):
        INVITED = 'invited', 'Ожидается'
        PRESENT = 'present', 'Присутствует'
        LEFT = 'left', 'Вышел'

    session = models.ForeignKey(LiveSession, on_delete=models.PROTECT, related_name='participants')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='session_participations')
    first_joined_at = models.DateTimeField(null=True, blank=True)
    recording_consent_at = models.DateTimeField(null=True, blank=True)
    last_joined_at = models.DateTimeField(null=True, blank=True)
    left_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.INVITED)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['session', 'user'], name='unique_session_participant'),
        ]


class LiveKitEvent(models.Model):
    event_id = models.CharField(max_length=128, unique=True)
    event_type = models.CharField(max_length=64)
    received_at = models.DateTimeField(auto_now_add=True)
