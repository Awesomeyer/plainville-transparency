from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.db import DB, insert_or_update_meeting_video
from pipeline.recordings import KP_BODY_SLUG, discover_recording_metadata


class RecordingMetadataTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "recordings.db"
        self.db = DB(str(self.db_path))
        self.db.connect()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def _insert_video(self, *, provider_id: str, baseline_seen: bool) -> int:
        return insert_or_update_meeting_video(
            self.db,
            {
                "body_slug": KP_BODY_SLUG,
                "meeting_date": "2026-06-15",
                "title": f"KP School Committee - June 15, 2026 {provider_id}",
                "source_url": f"https://videoplayer.telvue.com/player/test/media/{provider_id}",
                "video_provider": "telvue",
                "provider_id": provider_id,
                "thumbnail_url": f"https://example.test/{provider_id}.jpg",
            },
            baseline_seen=baseline_seen,
        )

    def test_discover_recording_metadata_defaults_to_nonbaseline_videos(self) -> None:
        baseline_id = self._insert_video(provider_id="baseline", baseline_seen=True)
        current_id = self._insert_video(provider_id="current", baseline_seen=False)

        rows = discover_recording_metadata(self.db)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["meeting_video_id"], current_id)
        self.assertNotEqual(rows[0]["meeting_video_id"], baseline_id)

        stored = self.db.fetchall("SELECT * FROM meeting_recordings")
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["provider"], "telvue")
        self.assertEqual(stored[0]["provider_id"], "current")
        self.assertEqual(stored[0]["page_url"], rows[0]["page_url"])
        self.assertEqual(stored[0]["transcript_status"], "not_started")

    def test_discover_recording_metadata_dry_run_does_not_write(self) -> None:
        self._insert_video(provider_id="current", baseline_seen=False)

        rows = discover_recording_metadata(self.db, dry_run=True)

        self.assertEqual(len(rows), 1)
        self.assertNotIn("id", rows[0])
        self.assertEqual(
            self.db.fetchone("SELECT COUNT(*) AS count FROM meeting_recordings"),
            {"count": 0},
        )

    def test_discover_recording_metadata_is_idempotent(self) -> None:
        self._insert_video(provider_id="current", baseline_seen=False)

        first = discover_recording_metadata(self.db)
        second = discover_recording_metadata(self.db)

        self.assertEqual(first[0]["id"], second[0]["id"])
        self.assertEqual(
            self.db.fetchone("SELECT COUNT(*) AS count FROM meeting_recordings"),
            {"count": 1},
        )


if __name__ == "__main__":
    unittest.main()
