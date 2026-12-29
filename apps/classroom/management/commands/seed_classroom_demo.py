import json
import os
import secrets
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.assignments.models import Assignment
from apps.courses.models import Course
from apps.groups.models import Enrollment, Group
from apps.materials.models import Lesson, Material, Module

DEMO_DATABASE = 'knewit_demo'
MARKER = 'KnewIT classroom synthetic fixture v1'
TEACHER = 'knewit_demo_teacher'
STUDENTS = [f'knewit_demo_student_{index:02d}' for index in range(1, 10)]
OUTSIDER = 'knewit_demo_outsider'


def _require_demo_database(confirmed_name):
    if (confirmed_name != DEMO_DATABASE or connection.vendor != 'postgresql'
            or connection.settings_dict['NAME'] != DEMO_DATABASE):
        raise CommandError('Select PostgreSQL knewit_demo and confirm its name explicitly.')
    with connection.cursor() as cursor:
        cursor.execute('SELECT current_database()')
        if cursor.fetchone()[0] != DEMO_DATABASE:
            raise CommandError('Connected database is not knewit_demo.')


def _credentials_target(target):
    if not target.is_absolute() or target.resolve().is_relative_to(settings.BASE_DIR):
        raise CommandError('Provide an absolute credentials path outside the repository.')
    return target


class Command(BaseCommand):
    help = 'Create a synthetic classroom fixture in the dedicated knewit_demo PostgreSQL database.'

    def add_arguments(self, parser):
        parser.add_argument('--confirm-demo-database', required=True)
        parser.add_argument('--credentials-file', type=Path, required=True)

    def handle(self, *args, **options):
        _require_demo_database(options['confirm_demo_database'])
        target = _credentials_target(options['credentials_file'])
        users = get_user_model()
        names = [TEACHER, *STUDENTS, OUTSIDER]
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_xact_lock(%s)', [842367153])
            if Course.objects.filter(teacher__username=TEACHER, description=MARKER).exists():
                self.stdout.write('Synthetic fixture already exists.')
                return
            if users.objects.filter(username__in=names).exists():
                raise CommandError('A reserved demonstration username already exists.')
            passwords = {name: secrets.token_urlsafe(24) for name in names}
            accounts = {
                name: users.objects.create_user(
                    username=name, password=passwords[name],
                    role='teacher' if name == TEACHER else 'student',
                ) for name in names
            }
            teacher = accounts[TEACHER]
            course = Course.objects.create(title='Демо · Python', description=MARKER, teacher=teacher)
            pilot = Group.objects.create(name='Демо · Основная группа', course=course)
            outside = Group.objects.create(name='Демо · Другая группа', course=course)
            Enrollment.objects.bulk_create([
                Enrollment(group=pilot if name in STUDENTS else outside, student=accounts[name])
                for name in [*STUDENTS, OUTSIDER]
            ])
            module = Module.objects.create(title='Основы Python', course=course, is_published=True)
            lesson = Lesson.objects.create(title='Переменные и функции', module=module, is_published=True)
            Material.objects.create(
                title='Пример функции', lesson=lesson, is_published=True,
                content='def double(value):\n    return value * 2',
            )
            Assignment.objects.create(
                task_name='Напишите функцию square', description='Приложите код и два примера вызова.',
                author=teacher, group=pilot,
            )
            try:
                descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                    json.dump(passwords, stream, indent=2)
            except OSError as exc:
                raise CommandError('Could not create the exclusive credentials file.') from exc
        self.stdout.write('Synthetic fixture created. Credentials were written to the requested file.')
