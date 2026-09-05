from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.db import (
    DB,
    insert_or_update_meeting_recording,
    insert_or_update_meeting_video,
)
from pipeline.recordings import (
    KP_BODY_SLUG,
    create_early_read_packet,
    discover_recording_metadata,
    extract_audio_slice,
    plan_audio_pilot,
    prepare_pilot_artifacts,
    probe_caption_availability,
    select_recording_pilot,
)


class FakeResponse:
    def __init__(self, text: str) -> None:
        self.text = text

    def raise_for_status(self) -> None:
        return None


class FakeCaptionSession:
    def __init__(self, page_html: str) -> None:
        self.page_html = page_html
        self.calls: list[dict] = []

    def get(self, url: str, **kwargs: object) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        return FakeResponse(self.page_html)


class FakeArtifactSession:
    def __init__(self, *, page_html: str, manifest_text: str = "#EXTM3U\n") -> None:
        self.page_html = page_html
        self.manifest_text = manifest_text
        self.calls: list[dict] = []

    def get(self, url: str, **kwargs: object) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if url.endswith(".m3u8"):
            return FakeResponse(self.manifest_text)
        return FakeResponse(self.page_html)


class FakeCompletedProcess:
    stdout = ""
    stderr = ""


class FakeFfmpegRunner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, command: list[str], **kwargs: object) -> FakeCompletedProcess:
        self.calls.append(command)
        Path(command[-1]).write_bytes(b"RIFFfake-wave")
        return FakeCompletedProcess()


def _telvue_page_with_tracks(tracks_json: str) -> str:
    return (
        "<html><script>"
        "Player.setupData['playlist'] = ["
        '{"title":"KP School Committee Meeting - June 2nd, 2026",'
        '"file":"https://telvuevod-secure.akamaized.net/vodhls/master.m3u8",'
        '"mediaid":"medium/1026491",'
        f'"tracks":{tracks_json}'
        "}"
        "];"
        "</script></html>"
    )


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

    def _insert_recording(self, *, provider_id: str = "1026491") -> int:
        return insert_or_update_meeting_recording(
            self.db,
            {
                "body_slug": KP_BODY_SLUG,
                "meeting_date": "2026-06-02",
                "title": "KP School Committee Meeting - June 2nd, 2026",
                "provider": "telvue",
                "provider_id": provider_id,
                "page_url": f"https://videoplayer.telvue.com/player/test/media/{provider_id}",
            },
        )

    def _update_recording_status(
        self,
        recording_id: int,
        *,
        transcript_status: str,
        error_summary: str | None = None,
    ) -> None:
        self.db.execute(
            """
            UPDATE meeting_recordings
            SET transcript_status = ?,
                error_summary = ?
            WHERE id = ?
            """,
            (transcript_status, error_summary, recording_id),
        )
        self.db.commit()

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

    def test_probe_caption_availability_marks_caption_found_for_telvue_tracks(self) -> None:
        recording_id = self._insert_recording()
        session = FakeCaptionSession(
            _telvue_page_with_tracks(
                '[{"kind":"captions","label":"English","file":"https://example.test/captions.vtt"}]'
            )
        )

        result = probe_caption_availability(
            self.db,
            provider_id="1026491",
            session=session,
        )

        self.assertTrue(result.caption_found)
        self.assertEqual(result.track_count, 1)
        self.assertEqual(result.transcript_status, "caption_found")
        self.assertEqual(
            session.calls[0]["url"],
            "https://videoplayer.telvue.com/player/test/media/1026491",
        )

        stored = self.db.fetchone(
            "SELECT transcript_status, error_summary FROM meeting_recordings WHERE id = ?",
            (recording_id,),
        )
        self.assertEqual(stored["transcript_status"], "caption_found")
        self.assertIn("advertised caption track", stored["error_summary"])

    def test_probe_caption_availability_preserves_status_when_no_tracks_exist(self) -> None:
        recording_id = self._insert_recording()

        result = probe_caption_availability(
            self.db,
            recording_id=recording_id,
            session=FakeCaptionSession(_telvue_page_with_tracks("[]")),
        )

        self.assertFalse(result.caption_found)
        self.assertEqual(result.track_count, 0)
        self.assertEqual(result.transcript_status, "not_started")

        stored = self.db.fetchone(
            "SELECT transcript_status, error_summary FROM meeting_recordings WHERE id = ?",
            (recording_id,),
        )
        self.assertEqual(stored["transcript_status"], "not_started")
        self.assertEqual(
            stored["error_summary"],
            "Caption probe found no advertised caption tracks in provider metadata.",
        )

    def test_probe_caption_availability_dry_run_does_not_update_queue_row(self) -> None:
        recording_id = self._insert_recording()

        result = probe_caption_availability(
            self.db,
            recording_id=recording_id,
            dry_run=True,
            session=FakeCaptionSession(
                _telvue_page_with_tracks(
                    '[{"kind":"subtitles","label":"English","file":"https://example.test/subs.vtt"}]'
                )
            ),
        )

        self.assertTrue(result.caption_found)
        stored = self.db.fetchone(
            "SELECT transcript_status, error_summary FROM meeting_recordings WHERE id = ?",
            (recording_id,),
        )
        self.assertEqual(stored["transcript_status"], "not_started")
        self.assertIsNone(stored["error_summary"])

    def test_select_recording_pilot_marks_one_recording_as_queued(self) -> None:
        recording_id = self._insert_recording()
        self._update_recording_status(
            recording_id,
            transcript_status="not_started",
            error_summary="Caption probe found no advertised caption tracks.",
        )

        result = select_recording_pilot(self.db, provider_id="1026491")

        self.assertEqual(result.recording_id, recording_id)
        self.assertEqual(result.previous_status, "not_started")
        self.assertEqual(result.transcript_status, "queued")
        self.assertFalse(result.dry_run)
        self.assertIn("Caption probe found no advertised caption tracks.", result.error_summary)
        self.assertIn("Selected for one-recording v3.6 audio pilot", result.error_summary)

        stored = self.db.fetchone(
            "SELECT transcript_status, error_summary FROM meeting_recordings WHERE id = ?",
            (recording_id,),
        )
        self.assertEqual(stored["transcript_status"], "queued")
        self.assertIn("media not downloaded", stored["error_summary"])

    def test_select_recording_pilot_dry_run_does_not_update_queue_row(self) -> None:
        recording_id = self._insert_recording()

        result = select_recording_pilot(
            self.db,
            recording_id=recording_id,
            dry_run=True,
        )

        self.assertTrue(result.dry_run)
        self.assertEqual(result.transcript_status, "queued")
        stored = self.db.fetchone(
            "SELECT transcript_status, error_summary FROM meeting_recordings WHERE id = ?",
            (recording_id,),
        )
        self.assertEqual(stored["transcript_status"], "not_started")
        self.assertIsNone(stored["error_summary"])

    def test_select_recording_pilot_rejects_terminal_rows(self) -> None:
        recording_id = self._insert_recording()
        self._update_recording_status(recording_id, transcript_status="skipped")

        with self.assertRaisesRegex(ValueError, "Cannot select skipped"):
            select_recording_pilot(self.db, recording_id=recording_id)

    def test_plan_audio_pilot_reports_metadata_without_requesting_media_url(self) -> None:
        recording_id = self._insert_recording()
        self._update_recording_status(recording_id, transcript_status="queued")
        session = FakeCaptionSession(
            _telvue_page_with_tracks(
                '[{"kind":"captions","label":"English","file":"https://example.test/subs.vtt"}]'
            ).replace(
                '"tracks":',
                '"duration":7052,'
                '"file":"https://telvuevod-secure.akamaized.net/vodhls/master.m3u8",'
                '"tracks":',
            )
        )

        result = plan_audio_pilot(self.db, provider_id="1026491", session=session)

        self.assertEqual(result.recording_id, recording_id)
        self.assertEqual(result.transcript_status, "queued")
        self.assertEqual(result.segment_seconds, 600)
        self.assertEqual(result.duration_seconds, 7052)
        self.assertEqual(result.estimated_segment_count, 12)
        self.assertTrue(result.media_url_advertised)
        self.assertEqual(result.media_url_host, "telvuevod-secure.akamaized.net")
        self.assertFalse(result.media_url_requested)
        self.assertEqual(len(session.calls), 1)
        self.assertEqual(
            session.calls[0]["url"],
            "https://videoplayer.telvue.com/player/test/media/1026491",
        )
        self.assertEqual(
            Path(result.artifact_dir).parts,
            ("artifacts", "recordings", "king-philip-school-committee", "2026-06-02"),
        )

    def test_plan_audio_pilot_requires_selected_queued_recording(self) -> None:
        recording_id = self._insert_recording()

        with self.assertRaisesRegex(ValueError, "must be queued"):
            plan_audio_pilot(
                self.db,
                recording_id=recording_id,
                session=FakeCaptionSession(_telvue_page_with_tracks("[]")),
            )

    def test_prepare_pilot_artifacts_writes_source_and_manifest_for_single_pilot(self) -> None:
        recording_id = self._insert_recording()
        self._update_recording_status(recording_id, transcript_status="queued")
        page_html = _telvue_page_with_tracks("[]").replace(
            '"tracks":',
            '"duration":7052,'
            '"file":"https://telvuevod-secure.akamaized.net/vodhls/master.m3u8",'
            '"tracks":',
        )
        session = FakeArtifactSession(
            page_html=page_html,
            manifest_text="#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=96000\nlow.m3u8\n",
        )

        result = prepare_pilot_artifacts(
            self.db,
            provider_id="1026491",
            fetch_media_manifest=True,
            artifact_root=self.db_path.parent / "artifacts",
            session=session,
        )

        self.assertEqual(result.recording_id, recording_id)
        self.assertEqual(result.provider_id, "1026491")
        self.assertEqual(result.duration_seconds, 7052)
        self.assertEqual(result.media_url_host, "telvuevod-secure.akamaized.net")
        self.assertTrue(result.media_manifest_requested)
        self.assertEqual(result.media_manifest_line_count, 3)
        self.assertFalse(result.transcript_content_created)
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(
            session.calls[0]["url"],
            "https://videoplayer.telvue.com/player/test/media/1026491",
        )
        self.assertEqual(
            session.calls[1]["url"],
            "https://telvuevod-secure.akamaized.net/vodhls/master.m3u8",
        )

        source_json = Path(result.source_json_path)
        manifest_path = Path(result.media_manifest_path or "")
        self.assertTrue(source_json.exists())
        self.assertTrue(manifest_path.exists())
        self.assertTrue(Path(result.segments_dir).is_dir())
        self.assertIn('"media_segments_downloaded": false', source_json.read_text())
        self.assertIn("#EXTM3U", manifest_path.read_text())

    def test_prepare_pilot_artifacts_rejects_non_pilot_provider_id(self) -> None:
        recording_id = self._insert_recording(provider_id="1031533")
        self._update_recording_status(recording_id, transcript_status="queued")

        with self.assertRaisesRegex(ValueError, "limited to provider_id 1026491"):
            prepare_pilot_artifacts(
                self.db,
                provider_id="1031533",
                artifact_root=self.db_path.parent / "artifacts",
                session=FakeArtifactSession(page_html=_telvue_page_with_tracks("[]")),
            )

    def test_extract_audio_slice_uses_lowest_variant_and_writes_metadata(self) -> None:
        recording_id = self._insert_recording()
        self._update_recording_status(recording_id, transcript_status="queued")
        artifact_root = self.db_path.parent / "artifacts"
        artifact_dir = artifact_root / "recordings" / "king-philip-school-committee" / "2026-06-02"
        artifact_dir.mkdir(parents=True)
        (artifact_dir / "segments").mkdir()
        (artifact_dir / "source.json").write_text(
            """
            {
              "recording_id": 1,
              "provider_id": "1026491",
              "media_url": "https://example.test/path/master.m3u8"
            }
            """,
            encoding="utf-8",
        )
        (artifact_dir / "media.master.m3u8").write_text(
            "#EXTM3U\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=3640024,RESOLUTION=1920x1080\n"
            "high.m3u8\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=339937,RESOLUTION=416x234\n"
            "low.m3u8\n",
            encoding="utf-8",
        )
        runner = FakeFfmpegRunner()

        result = extract_audio_slice(
            self.db,
            provider_id="1026491",
            start_seconds=0,
            duration_seconds=30,
            artifact_root=artifact_root,
            runner=runner,
        )

        self.assertEqual(result.recording_id, recording_id)
        self.assertEqual(result.provider_id, "1026491")
        self.assertEqual(result.input_manifest_url, "https://example.test/path/low.m3u8")
        self.assertEqual(len(runner.calls), 1)
        self.assertIn("-t", runner.calls[0])
        self.assertIn("30", runner.calls[0])
        self.assertIn("-headers", runner.calls[0])
        self.assertTrue(
            any("Referer: https://videoplayer.telvue.com/" in arg for arg in runner.calls[0])
        )
        self.assertIn("https://example.test/path/low.m3u8", runner.calls[0])
        self.assertTrue(Path(result.slice_path).exists())
        metadata = Path(result.slice_metadata_path).read_text(encoding="utf-8")
        self.assertIn('"full_media_downloaded": false', metadata)
        self.assertIn('"full_audio_extracted": false', metadata)
        self.assertIn('"transcription_performed": false', metadata)
        self.assertIn('"transcript_content_created": false', metadata)

        stored = self.db.fetchone(
            """
            SELECT transcript_status, transcript_path, summary_path
            FROM meeting_recordings
            WHERE id = ?
            """,
            (recording_id,),
        )
        self.assertEqual(stored["transcript_status"], "queued")
        self.assertIsNone(stored["transcript_path"])
        self.assertIsNone(stored["summary_path"])

    def test_extract_audio_slice_rejects_non_pilot_provider_id(self) -> None:
        recording_id = self._insert_recording(provider_id="1031533")
        self._update_recording_status(recording_id, transcript_status="queued")

        with self.assertRaisesRegex(ValueError, "limited to provider_id 1026491"):
            extract_audio_slice(
                self.db,
                provider_id="1031533",
                artifact_root=self.db_path.parent / "artifacts",
                runner=FakeFfmpegRunner(),
            )

    def test_create_early_read_packet_writes_traceable_local_shell(self) -> None:
        recording_id = self._insert_recording(provider_id="1031533")
        artifact_root = self.db_path.parent / "artifacts"

        result = create_early_read_packet(
            self.db,
            recording_id=recording_id,
            agenda_sections=("Budget update", "Public comment"),
            slices=((0, 30), (600, 660)),
            transcript_path="artifacts/recordings/kp/2026-06-02/segments/0000-0030.txt",
            artifact_root=artifact_root,
        )

        packet = Path(result.packet_path)
        self.assertTrue(packet.exists())
        text = packet.read_text(encoding="utf-8")
        self.assertIn("Provider ID: 1031533", text)
        self.assertIn("Budget update", text)
        self.assertIn("0s–30s", text)
        self.assertIn("faster-whisper", text)
        self.assertIn("Full-meeting transcription performed: no", text)
        self.assertIn("awaiting human review", text)
        self.assertEqual(self.db.fetchone("SELECT transcript_status FROM meeting_recordings"),
                         {"transcript_status": "not_started"})

    def test_create_early_read_packet_dry_run_does_not_write_or_access_media(self) -> None:
        recording_id = self._insert_recording(provider_id="1031533")
        artifact_root = self.db_path.parent / "artifacts"

        result = create_early_read_packet(
            self.db,
            recording_id=recording_id,
            agenda_sections=("Consent agenda",),
            slices=((120, 180),),
            artifact_root=artifact_root,
            dry_run=True,
        )

        self.assertTrue(result.dry_run)
        self.assertFalse(Path(result.packet_path).exists())
        self.assertFalse((artifact_root / "recordings").exists())

    def test_create_early_read_packet_rejects_non_kp_recording(self) -> None:
        recording_id = insert_or_update_meeting_recording(
            self.db,
            {
                "body_slug": "Plainville School Committee",
                "meeting_date": "2026-06-02",
                "title": "Other body",
                "provider": "telvue",
                "provider_id": "other",
                "page_url": "https://example.test/other",
            },
        )

        with self.assertRaisesRegex(ValueError, "limited to King Philip School Committee"):
            create_early_read_packet(self.db, recording_id=recording_id)


if __name__ == "__main__":
    unittest.main()
