from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.db import DB
from pipeline.kp_videos import (
    _extract_playlist_content_id,
    _fetch_telvue_playlist_items,
    _meeting_date_from_title,
    discover_kp_meeting_videos,
    import_kp_meeting_video_url,
    resolve_telvue_meeting_video,
)


class FakeResponse:
    def __init__(
        self,
        *,
        text: str = "",
        payload: dict | None = None,
        url: str = "https://example.test",
    ) -> None:
        self.text = text
        self._payload = payload or {}
        self.url = url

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


class FakeTelVueSession:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def get(self, url: str, **kwargs: object) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        return FakeResponse(
            url=(
                "https://videoplayer.telvue.com/player/LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui/"
                "media/1023024?fullscreen=false&showtabssearch=false"
            ),
            text=(
                "<html><head><title>KP School Committee Meeting May 14, 2026</title></head>"
                "<script>"
                "Player.setupData['playlist'] = ["
                '{"title":"KP School Committee Meeting May 14, 2026",'
                '"file":"https://telvuevod-secure.akamaized.net/vodhls/master.m3u8",'
                '"mediaid":"medium/1023024",'
                '"image":"/dynamicthumb/1023024.jpg",'
                '"duration":1766,'
                '"tracks":[]}'
                "];"
                "</script></html>"
            ),
        )


class FakeTelVuePlaylistSession:
    def get(self, url: str, **kwargs: object) -> FakeResponse:
        return FakeResponse(
            url=url,
            text=(
                '<html><body><ol id="collection-items">'
                '<li class="list-group-item video-item-container collection-item">'
                '<a href="/player/LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui/playlists/11739/media/1012021">'
                '<img class="video-thumbnail" src="/dynamicthumb/march.jpg" />'
                "</a>"
                '<span class="h4 title block">KP School Committee - March 23, 2026</span>'
                "</li>"
                '<li class="list-group-item video-item-container collection-item">'
                '<a href="/player/LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui/playlists/11739/media/1023024">'
                '<img class="video-thumbnail" src="/dynamicthumb/may.jpg" />'
                "</a>"
                '<span class="h4 title block">KP School Committee Meeting May 14, 2026</span>'
                "</li>"
                "</ol></body></html>"
            ),
        )


class FakeCombinedVideoSession(FakeSession):
    def get(self, url: str, **kwargs: object) -> FakeResponse:
        if "videoplayer.telvue.com" in url:
            return FakeTelVuePlaylistSession().get(url, **kwargs)
        return super().get(url, **kwargs)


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

    def test_resolves_telvue_short_link_metadata(self) -> None:
        video = resolve_telvue_meeting_video(
            "https://u.peg.tv/s/npubgw",
            session=FakeTelVueSession(),
        )

        self.assertEqual(video.video_provider, "telvue")
        self.assertEqual(video.provider_id, "1023024")
        self.assertEqual(video.title, "KP School Committee Meeting May 14, 2026")
        self.assertEqual(video.meeting_date, "2026-05-14")
        self.assertEqual(
            video.source_url,
            "https://videoplayer.telvue.com/player/LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui/media/1023024",
        )

    def test_import_telvue_url_records_new_video_as_nonbaseline(self) -> None:
        video_id = import_kp_meeting_video_url(
            self.db,
            "https://u.peg.tv/s/npubgw",
            session=FakeTelVueSession(),
        )

        row = self.db.fetchone("SELECT * FROM meeting_videos WHERE id = ?", (video_id,))

        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["video_provider"], "telvue")
        self.assertEqual(row["provider_id"], "1023024")
        self.assertEqual(row["baseline_seen"], 0)

    def test_fetch_telvue_kp_playlist_items(self) -> None:
        videos = _fetch_telvue_playlist_items(session=FakeTelVuePlaylistSession())

        self.assertEqual([video.provider_id for video in videos], ["1012021", "1023024"])
        self.assertEqual(videos[0].video_provider, "telvue")
        self.assertEqual(videos[0].meeting_date, "2026-03-23")
        self.assertEqual(
            videos[0].source_url,
            "https://videoplayer.telvue.com/player/LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui/media/1012021",
        )
        self.assertEqual(
            videos[0].thumbnail_url,
            "https://videoplayer.telvue.com/dynamicthumb/march.jpg",
        )

    def test_telvue_playlist_archive_items_do_not_repeat_known_dates(self) -> None:
        self.db.execute(
            """
            INSERT INTO meeting_videos
                (body_slug, meeting_date, title, source_url, video_provider, provider_id,
                 baseline_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "King Philip School Committee",
                "2026-05-14",
                "Known May video",
                "https://videoplayer.telvue.com/player/LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui/"
                "media/1023024",
                "telvue",
                "1023024",
                0,
            ),
        )
        self.db.commit()

        discover_kp_meeting_videos(self.db, session=FakeCombinedVideoSession())
        row = self.db.fetchone(
            "SELECT baseline_seen FROM meeting_videos WHERE video_provider = 'telvue' "
            "AND provider_id = '1012021'"
        )

        self.assertEqual(row, {"baseline_seen": 1})


if __name__ == "__main__":
    unittest.main()
