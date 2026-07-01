import tempfile
import unittest
from pathlib import Path

from pipeline.db import DB
from pipeline.northtv_videos import (
    discover_northtv_meeting_videos,
    parse_northtv_index,
    resolve_northtv_episode_mp4,
)

INDEX_HTML = """
<html><body>
  <h1>Plainville Select Board</h1>
  <h3>
    <a href="/plainville-select-board/plainville-select-board-5-26-26">
      Plainville Select Board 5-26-26
    </a>
  </h3>
  <h3>
    <a href="https://plainville.northtv.net/plainville-select-board/plainville-select-board-5-11-26">
      Plainville Select Board 5-11-26
    </a>
  </h3>
  <h3>No link heading</h3>
</body></html>
"""


class FakeResponse:
    def __init__(self, *, text: str) -> None:
        self.text = text

    def raise_for_status(self) -> None:
        return None


class FakeSession:
    def get(self, url: str, **kwargs: object) -> FakeResponse:
        return FakeResponse(text=INDEX_HTML)


class FakeEpisodeSession:
    def get(self, url: str, **kwargs: object) -> FakeResponse:
        return FakeResponse(
            text=(
                '<video src="https://reflect-vod-northtv.cablecast.tv/store-13/'
                '9438-Plainville-Select-Board-5-26-26-v2/vod.mp4"></video>'
            )
        )


class NorthTVVideoDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "videos.db"
        self.db = DB(str(self.db_path))
        self.db.connect()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def test_parse_northtv_index_extracts_episode_links(self) -> None:
        videos = parse_northtv_index(
            "Select Board",
            "https://plainville.northtv.net/plainville-select-board",
            INDEX_HTML,
        )

        self.assertEqual(len(videos), 2)
        self.assertEqual(videos[0].body_slug, "Select Board")
        self.assertEqual(videos[0].meeting_date, "2026-05-26")
        self.assertEqual(videos[0].title, "Plainville Select Board 5-26-26")
        self.assertEqual(
            videos[0].source_url,
            "https://plainville.northtv.net/plainville-select-board/"
            "plainville-select-board-5-26-26",
        )
        self.assertEqual(
            videos[0].provider_id,
            "plainville-select-board:plainville-select-board-5-26-26",
        )

    def test_parse_plainville_school_index_skips_kp_cross_posts(self) -> None:
        videos = parse_northtv_index(
            "Plainville School Committee",
            "https://plainville.northtv.net/plainville-school-committee",
            """
            <html><body>
              <h3><a href="/plainville-school-committee/plainville-school-committee-5-14-26">
                Plainville School Committee 5-14-26
              </a></h3>
              <h3><a href="/plainville-school-committee/kp-school-committee-9-8-25">
                KP School Committee Meeting 9-8-25
              </a></h3>
              <h3><a href="/plainville-school-committee/king-philip-school-committee-1-27-20">
                King Philip School Committee 1-27-20
              </a></h3>
            </body></html>
            """,
        )

        self.assertEqual(len(videos), 1)
        self.assertEqual(videos[0].title, "Plainville School Committee 5-14-26")

    def test_resolve_episode_mp4_extracts_direct_cablecast_url(self) -> None:
        mp4_url = resolve_northtv_episode_mp4(
            "https://plainville.northtv.net/plainville-select-board/plainville-select-board-5-26-26",
            session=FakeEpisodeSession(),
        )

        self.assertEqual(
            mp4_url,
            "https://reflect-vod-northtv.cablecast.tv/store-13/"
            "9438-Plainville-Select-Board-5-26-26-v2/vod.mp4",
        )

    def test_first_run_records_body_archive_as_baseline(self) -> None:
        ids = discover_northtv_meeting_videos(
            self.db,
            body_slug="Select Board",
            session=FakeSession(),
        )

        rows = self.db.fetchall("SELECT body_slug, baseline_seen FROM meeting_videos ORDER BY id")

        self.assertEqual(len(ids), 2)
        self.assertEqual(
            rows,
            [
                {"body_slug": "Select Board", "baseline_seen": 1},
                {"body_slug": "Select Board", "baseline_seen": 1},
            ],
        )

    def test_later_run_records_new_items_as_digest_eligible(self) -> None:
        self.db.execute(
            """
            INSERT INTO meeting_videos
                (body_slug, meeting_date, title, source_url, video_provider, provider_id,
                 baseline_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Select Board",
                "2026-05-11",
                "Existing Select Board video",
                "https://plainville.northtv.net/existing",
                "northtv",
                "existing",
                1,
            ),
        )
        self.db.commit()

        ids = discover_northtv_meeting_videos(
            self.db,
            body_slug="Select Board",
            session=FakeSession(),
        )
        rows = self.db.fetchall(
            """
            SELECT title, baseline_seen
            FROM meeting_videos
            WHERE id IN (?, ?)
            ORDER BY title
            """,
            tuple(ids),
        )

        self.assertEqual(
            rows,
            [
                {"title": "Plainville Select Board 5-11-26", "baseline_seen": 0},
                {"title": "Plainville Select Board 5-26-26", "baseline_seen": 0},
            ],
        )


if __name__ == "__main__":
    unittest.main()
