from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.db import DB
from pipeline.kp_videos import (
    _extract_playlist_content_id,
    _meeting_date_from_title,
    discover_kp_meeting_videos,
)


class FakeResponse:
    def __init__(self, *, text: str = "", payload: dict | None = None) -> None:
        self.text = text
        self._payload = payload or {}

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class FakeSession:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def get(self, url: str, **kwargs: object) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if "wrenthamcable8.com" in url:
            return FakeResponse(
                text=(
                    '<iframe src="https://iframe.dacast.com/playlist/'
                    "e394ef04-ce46-333e-91d6-df499606453a/"
                    'f0e875c7-3fef-da46-a98c-a9aa981b51a7"></iframe>'
                )
            )
        return FakeResponse(
            payload={
                "contentInfo": {
                    "features": {
                        "playlist": {
                            "contents": [
                                {
                                    "id": (
                                        "e394ef04-ce46-333e-91d6-df499606453a-vod-"
                                        "ec800a26-d498-4e02-9072-7637fbafe900"
                                    ),
                                    "title": "KP School Committee - March 23, 2026",
                                    "thumbnailUrl": "https://example.test/thumb",
                                }
                            ]
                        }
                    }
                }
            }
        )


class KPVideoDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "videos.db"
        self.db = DB(str(self.db_path))
        self.db.connect()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def test_extracts_playlist_content_id_from_iframe(self) -> None:
        content_id = _extract_playlist_content_id(
            '<iframe src="https://iframe.dacast.com/playlist/'
            "e394ef04-ce46-333e-91d6-df499606453a/"
            'f0e875c7-3fef-da46-a98c-a9aa981b51a7"></iframe>'
        )

        self.assertEqual(
            content_id,
            "e394ef04-ce46-333e-91d6-df499606453a-playlist-f0e875c7-3fef-da46-a98c-a9aa981b51a7",
        )

    def test_meeting_date_from_title_handles_ordinal_dates(self) -> None:
        self.assertEqual(
            _meeting_date_from_title("KP School Committee Meeting - April 28th, 2025"),
            "2025-04-28",
        )

    def test_discovery_records_first_run_as_baseline(self) -> None:
        ids = discover_kp_meeting_videos(self.db, session=FakeSession())
        row = self.db.fetchone("SELECT * FROM meeting_videos WHERE id = ?", (ids[0],))

        self.assertEqual(len(ids), 1)
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["title"], "KP School Committee - March 23, 2026")
        self.assertEqual(row["meeting_date"], "2026-03-23")
        self.assertEqual(row["baseline_seen"], 1)
        self.assertEqual(
            row["source_url"],
            "https://iframe.dacast.com/vod/e394ef04-ce46-333e-91d6-df499606453a/"
            "ec800a26-d498-4e02-9072-7637fbafe900",
        )

    def test_discovery_after_baseline_records_new_items_as_nonbaseline(self) -> None:
        discover_kp_meeting_videos(self.db, session=FakeSession())
        self.db.execute("DELETE FROM meeting_videos")
        self.db.execute(
            """
            INSERT INTO meeting_videos
                (body_slug, title, source_url, video_provider, provider_id, baseline_seen)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "King Philip School Committee",
                "Existing",
                "https://example.test/existing",
                "dacast",
                "existing",
                1,
            ),
        )
        self.db.commit()

        ids = discover_kp_meeting_videos(self.db, session=FakeSession())
        row = self.db.fetchone("SELECT baseline_seen FROM meeting_videos WHERE id = ?", (ids[0],))

        self.assertEqual(row, {"baseline_seen": 0})


if __name__ == "__main__":
    unittest.main()
