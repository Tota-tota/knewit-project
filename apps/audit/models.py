from django.db import models
from django.conf import settings


class AuditLog(models.Model):

    class Action(models.TextChoices):
        LOGIN = 'login', 'Login'
        LOGOUT = 'logout', 'Logout'
        GROUP_CREATED = 'group_created', 'Group created'
        STUDENT_ENROLLED = 'student_enrolled', 'Student enrolled'
        STUDENT_REMOVED = 'student_removed', 'Student removed'
        ENROLLMENT_RESTORED = 'enrollment_restored', 'Enrollment restored'
        MODULE_CREATED = 'module_created', 'Module created'
        MODULE_UPDATED = 'module_updated', 'Module updated'
        LESSON_CREATED = 'lesson_created', 'Lesson created'
        LESSON_UPDATED = 'lesson_updated', 'Lesson updated'
        MATERIAL_CREATED = 'material_created', 'Material created'
        MATERIAL_UPDATED = 'material_updated', 'Material updated'
        SESSION_CREATED = 'session_created', 'Session created'
        SESSION_STARTED = 'session_started', 'Session started'
        SESSION_ENDED = 'session_ended', 'Session ended'
        RECORDING_CHANGED = 'recording_changed', 'Recording changed'
        PARTICIPANT_CHANGED = 'participant_changed', 'Participant changed'

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='audit_logs'
    )

    action = models.CharField(
        max_length=50,
        choices=Action.choices
    )

    target_type = models.CharField(
        max_length=50,
        blank=True
    )

    target_id = models.PositiveBigIntegerField(
        null=True,
        blank=True
    )

    details = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True
    )

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.actor} - {self.action} - {self.created_at}'
