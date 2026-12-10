from pathlib import PurePosixPath

from asgiref.sync import async_to_sync
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.classroom.models import LessonRecording
from apps.classroom.services import list_room_recordings
from apps.classroom.views import _update_recording


async def find_egress(recording):
    async for info in list_room_recordings(recording.session.room_name):
        if recording.egress_id == info.egress_id:
            return info
        outputs = info.room_composite.file_outputs
        if outputs and PurePosixPath(outputs[0].filepath).name == recording.file_key:
            return info
    return None


class Command(BaseCommand):
    help = 'Recover unfinished recordings from LiveKit without starting another Egress.'

    def handle(self, *args, **options):
        candidates = LessonRecording.objects.select_related('session').filter(
            status__in=['pending', 'recording', 'processing', 'failed'],
        )
        errors = 0
        for recording in candidates.iterator():
            try:
                info = async_to_sync(find_egress)(recording)
            except Exception:
                errors += 1
                continue
            if info is None:
                self.stdout.write(f'Recording {recording.pk}: no matching Egress found')
                continue
            with transaction.atomic():
                current = LessonRecording.objects.select_for_update().get(pk=recording.pk)
                _update_recording(current, info)
        if errors:
            raise CommandError(f'LiveKit could not be queried for {errors} recording(s).')
