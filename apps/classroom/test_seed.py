import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase

from apps.assignments.models import Assignment
from apps.groups.models import Enrollment
from apps.materials.models import Material

COMMAND = 'apps.classroom.management.commands.seed_classroom_demo'


class SeedClassroomTests(TestCase):
    def test_requires_dedicated_database(self):
        with self.assertRaises(CommandError):
            call_command('seed_classroom_demo', confirm_demo_database='knewit_demo',
                         credentials_file=Path('uncreated.json'), stdout=StringIO())

    def test_creates_once_with_distinct_credentials_and_preserves_collisions(self):
        users = get_user_model()
        with patch(COMMAND + '.DEMO_DATABASE', connection.settings_dict['NAME']), TemporaryDirectory() as directory:
            path = Path(directory) / 'accounts.json'
            options = {'confirm_demo_database': connection.settings_dict['NAME'],
                       'credentials_file': path, 'stdout': StringIO()}
            collision = users.objects.create(username='knewit_demo_student_01', first_name='Existing')
            with self.assertRaises(CommandError):
                call_command('seed_classroom_demo', **options)
            self.assertFalse(path.exists())
            collision.refresh_from_db()
            self.assertEqual(collision.first_name, 'Existing')
            collision.username = 'untouched-existing-user'
            collision.save(update_fields=['username'])
            call_command('seed_classroom_demo', **options)
            credentials = json.loads(path.read_text(encoding='utf-8'))
            call_command('seed_classroom_demo', **options)
            self.assertEqual((len(credentials), len(set(credentials.values()))), (11, 11))
            self.assertEqual((Enrollment.objects.count(), Assignment.objects.count(), Material.objects.count()), (10, 1, 1))
            self.assertEqual(json.loads(path.read_text(encoding='utf-8')), credentials)
            teacher = users.objects.get(username='knewit_demo_teacher')
            self.assertTrue(teacher.check_password(credentials[teacher.username]))
