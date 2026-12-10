from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def default_deadline():
    return timezone.now() + timedelta(weeks = 1)

class Assignment(models.Model):
    task_name = models.CharField(max_length = 255)
    description = models.TextField(blank = True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete = models.PROTECT,
        related_name ='assignments',
        limit_choices_to = {'role': 'teacher'},
    )
    group = models.ForeignKey(
        'groups.Group',
        on_delete=models.PROTECT,
        related_name='assignments',
        null=True,
        blank=True,
        help_text='Старые задания без группы недоступны ученикам до ручной привязки.',
    )
    deadline = models.DateTimeField(default = default_deadline)
    created_at = models.DateTimeField(auto_now_add = True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.task_name

    def clean(self):
        super().clean()
        if self.group_id and self.author_id and self.group.course.teacher_id != self.author_id:
            raise ValidationError({'group': 'Преподаватель может назначать задания только своим группам.'})


class Submission(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = 'submitted', 'Сдано'
        ACCEPTED = 'accepted', 'Принято'
        NEEDS_REVISION = 'needs_revision', 'Нужны доработки'


    assignment = models.ForeignKey(
        Assignment,
        related_name = 'submissions',
        on_delete=models.PROTECT,
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name = 'submissions',
        on_delete=models.PROTECT,
    )
    description = models.TextField()
    submitted_at = models.DateTimeField(auto_now_add = True)
    status = models.CharField(
        max_length=50,
        choices = Status.choices,
        default = Status.SUBMITTED
    )
    teacher_comment = models.TextField(blank=True)
    attempt = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['assignment', 'student', 'attempt']
        constraints = [
            models.UniqueConstraint(fields=['assignment', 'student', 'attempt'], name='unique_submission_attempt'),
        ]

    def __str__(self):
        return f'{self.student} -> {self.assignment} (попытка {self.attempt})'
