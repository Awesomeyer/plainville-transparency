from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from api.automatic_summary import PREVIEW_ROOT, DocumentSource, Snapshot, load_snapshot
from pipeline.direct_publication_preview import store_snapshot
from pipeline.recording_pilot import (
    BODY,
    MEETING_DATE,
    PACKET_URL,
    SOURCE_DURATION,
    SOURCE_TITLE,
    SOURCE_URL,
    run_pilot,
)
from tests.rehearse_phase1 import FixtureAccount, fixture_renderer


class RecordingPilotTests(unittest.TestCase):
    def setUp(self):
        PREVIEW_ROOT.mkdir(parents=True, exist_ok=True)
        workspace = tempfile.TemporaryDirectory(dir=PREVIEW_ROOT)
        self.addCleanup(workspace.cleanup)
        self.directory = Path(workspace.name)
        (self.directory / "packet.pdf").write_bytes(b"test PDF")
        (self.directory / "chunk-000.flac").write_bytes(b"test audio")
        (self.directory / "chunk-001.flac").write_bytes(b"test audio")
        source = DocumentSource(
            document_id=7,
            title="Official packet",
            kind="packet",
            media="pdf",
            url=PACKET_URL,
            meeting_date=MEETING_DATE,
            saved_path="packet.pdf",
            retrieved_at="2026-10-19T22:00:00+00:00",
        )
        prior = Snapshot(
            format="automatic-local-1",
            meeting_id=1,
            body=BODY,
            meeting_date=MEETING_DATE,
            source_kind="packet",
            source_title=source.title,
            source_url=PACKET_URL,
            source_note="From the packet",
            source_sha256="0" * 64,
            input_identity="0" * 64,
            summary_text="## Packet-only coverage",
            generation_mode="saved-response-replay",
            model_used="fixture",
            generated_at=source.retrieved_at,
            published_at=source.retrieved_at,
            document_sources=[source],
            completed_document_ids=[7],
        )
        store_snapshot(prior, self.directory)
        self.prior = self.snapshot_bytes()
        duration = SOURCE_DURATION + 0.16
        self.inputs = {
            "transcript_path": {
                "complete": True,
                "source": SOURCE_URL,
                "model": "small.en",
                "chunks": [
                    {"chunk": "chunk-000.flac", "offset": 0, "duration": 5, "segments": 1},
                    {
                        "chunk": "chunk-001.flac",
                        "offset": 5,
                        "duration": duration - 5,
                        "segments": 1,
                    },
                ],
                "segments": [
                    {"start": 1.5, "end": 3, "text": "Opening passage."},
                    {"start": 5.6, "end": 9, "text": "Closing passage."},
                ],
            },
            "source_metadata": {
                "page_url": SOURCE_URL,
                "playlist": {
                    "mediaid": "medium/1052669",
                    "title": SOURCE_TITLE,
                    "duration": SOURCE_DURATION,
                    "tracks": [],
                },
            },
            "audio_validation": {
                "chunks": [
                    {"chunk": "chunk-000.flac", "duration": 5},
                    {"chunk": "chunk-001.flac", "duration": duration - 5},
                ],
                "source_seconds": SOURCE_DURATION,
                "total_seconds": duration,
            },
            "verification": {
                "complete": True,
                "source_url": SOURCE_URL,
                "model": "small.en",
                "audio_chunks": 2,
                "audio_seconds": duration,
                "source_seconds_rounded": SOURCE_DURATION,
                "transcript_segments": 2,
                "first_timestamp": 1.5,
                "last_timestamp": 9,
            },
        }

    def snapshot_bytes(self):
        return (self.directory / "meeting-1.json").read_bytes()

    def invoke(self, generator, account=FixtureAccount):
        paths = {}
        for key, data in self.inputs.items():
            path = self.directory / f"{key}.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            paths[key] = path
        return run_pilot(
            self.directory,
            1,
            **paths,
            audio_directory=self.directory,
            executable="fixture",
            renderer=fixture_renderer,
            generator=generator,
            account_factory=account,
            generation_mode="saved-response-replay",
        )

    def test_incomplete_wrong_source_and_unordered_segments_preserve_document_page(self):
        transcript = self.inputs["transcript_path"]
        chunks = transcript["chunks"]
        first, last = transcript["segments"]
        generator = Mock()
        for key, bad_value, reason in [
            ("complete", False, "incomplete"),
            ("source", SOURCE_URL + "0", "does not match"),
            ("segments", [dict(first, end=6.8), dict(last, end=6.5)], "out-of-order"),
            ("chunks", [chunks[0], dict(chunks[1], offset=6)], "timeline"),
            ("segments", [dict(first, start=5.1, end=5.5), last], "outside its audio chunk"),
        ]:
            with self.subTest(key=key):
                original = transcript[key]
                transcript[key] = bad_value
                result = self.invoke(generator)
                self.assertEqual(result["metrics"]["status"], "failed")
                self.assertIn(reason, result["metrics"]["reason"])
                self.assertEqual(self.snapshot_bytes(), self.prior)
                transcript[key] = original
        generator.assert_not_called()

    def test_same_date_meeting_without_its_official_packet_is_refused(self):
        snapshot = load_snapshot(self.directory, 1)
        different_packet = snapshot.document_sources[0].model_copy(
            update={
                "url": "https://www.kingphilip.org/subcommittee.pdf",
            }
        )
        store_snapshot(
            snapshot.model_copy(update={"document_sources": [different_packet]}), self.directory
        )
        prior = self.snapshot_bytes()
        generator = Mock()
        result = self.invoke(generator)
        self.assertEqual(result["metrics"]["stage"], "recording_input")
        self.assertIn("official packet", result["metrics"]["reason"])
        self.assertEqual(self.snapshot_bytes(), prior)
        generator.assert_not_called()

    def test_generation_failure_reserve_and_recovery_on_same_url(self):
        failed = self.invoke(Mock(return_value=1))
        self.assertEqual(failed["metrics"]["stage"], "generation")
        self.assertEqual(failed["metrics"]["status"], "failed")
        self.assertEqual(self.snapshot_bytes(), self.prior)

        class ReserveAccount(FixtureAccount):
            def observe(self):
                reading = super().observe()
                reading["buckets"]["codex"]["primary"]["used_percent"] = 75
                return reading

        blocked = Mock()
        deferred = self.invoke(blocked, account=ReserveAccount)
        self.assertEqual(deferred["metrics"]["status"], "deferred")
        blocked.assert_not_called()
        self.assertEqual(self.snapshot_bytes(), self.prior)

        def generate(run_dir, prompt, images, *_):
            _, _, data = prompt.partition("Source data: ")
            supplied = json.loads(data)
            self.assertEqual(len(images), 1)
            self.assertEqual(supplied["sources"][0]["image_range"], [1, 1])
            self.assertEqual(
                supplied["transcript"],
                [
                    ["00:00:01", "00:00:03", "Opening passage."],
                    ["00:00:05", "00:00:09", "Closing passage."],
                ],
            )
            self.assertNotIn("No recording or transcript is supplied", prompt)
            (run_dir / "summary.md").write_text(
                f"## Recording update\n\n[Packet, PDF p. 1]({PACKET_URL}#page=1) "
                f"[Video timestamp: 00:00:05]({SOURCE_URL})",
                encoding="utf-8",
            )
            return 0

        result = self.invoke(generate)
        self.assertEqual(result["metrics"]["status"], "published_locally")
        self.assertEqual(result["local_url"], "/meetings/1")
        saved = load_snapshot(self.directory, 1)
        self.assertEqual(saved.completed_document_ids, [7])
        self.assertEqual(saved.recording_source.segment_count, 2)
        run_dir = Path(result["run_directory"])
        self.assertEqual(
            json.loads(self.prior), json.loads((run_dir / "previous-snapshot.json").read_text())
        )
        self.assertEqual(
            json.loads((self.directory / saved.recording_source.transcript_path).read_text()),
            self.inputs["transcript_path"],
        )
        page = Path(result["page"]).read_text(encoding="utf-8")
        self.assertLess(page.index("Recording update"), page.index("Agenda"))
        self.assertLess(page.index(f"{PACKET_URL}#page=1"), page.index("Video timestamp: 00:00:05"))
        self.assertIn('href="' + SOURCE_URL + '"', page)
        self.assertIn("Open official recording", page)
        self.assertIn("Open the recording and seek to the time shown in each citation.", page)
        self.assertIn("Audio from the start through 02:15:39 was processed", page)
