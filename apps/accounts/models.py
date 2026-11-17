from django.contrib.auth.models import AbstractUser
from django.db import models

class User(AbstractUser):
    class Role(models.TextChoices):
        Admin = 'admin', 'Admin'
        Student = 'student', 'Student'
        Teacher = 'teacher', 'Teacher'
        Manager = 'manager', 'Manager'
        Parent = 'parent', 'Parent'

    role = models.CharField(
        max_length=10,
        choices = Role.choices,
        default = Role.Student
    )