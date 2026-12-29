from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase

from .views import _complete_mp4, _recording_file


def box(kind, payload):
    return (len(payload) + 8).to_bytes(4, 'big') + kind + payload


class RecordingMP4Tests(SimpleTestCase):
    def test_storage_error_is_logged_without_exposing_the_path(self):
        with patch.object(Path, 'resolve', side_effect=OSError('/private/storage/recording.mp4')):
            with self.assertLogs('apps.classroom.views', level='WARNING') as logged:
                self.assertIsNone(_recording_file('recording.mp4'))
        self.assertIn('OSError', logged.output[0])
        self.assertNotIn('/private/storage', logged.output[0])

    def test_accepts_complete_top_level_boxes(self):
        data = box(b'ftyp', b'isom') + box(b'mdat', b'media bytes') + box(b'moov', b'metadata')
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'recording.mp4'
            path.write_bytes(data)
            self.assertTrue(_complete_mp4(path, len(data)))

    def test_rejects_missing_or_truncated_boxes(self):
        data = box(b'ftyp', b'isom') + box(b'mdat', b'media bytes')
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'recording.mp4'
            for damaged in (data, data + box(b'moov', b'metadata')[:-1]):
                with self.subTest(size=len(damaged)):
                    path.write_bytes(damaged)
                    self.assertFalse(_complete_mp4(path, len(damaged)))
