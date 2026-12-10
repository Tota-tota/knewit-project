from django.db import models
from django.conf import settings


class Group(models.Model):
    name = models.CharField(max_length=200)

    course = models.ForeignKey(
        'courses.Course',
        on_delete=models.PROTECT,
        related_name='groups'
    )

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Enrollment(models.Model):
    group = models.ForeignKey(
        Group,
        on_delete=models.PROTECT,
        related_name='enrollments'
    )

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        limit_choices_to={'role': 'student'},
        related_name='enrollments'
    )

    is_active = models.BooleanField(default=True)
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['group', 'student'],
                name='unique_student_group'
            )
        ]

    def __str__(self):
        return f'{self.student} - {self.group}'