from __future__ import annotations

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from pipeline.kp_recording import (
    CAPTION_MODEL,
    RecordingAssociationError,
    load_recording,
    prepare_recording,
)
from pipeline.kp_transcribe import MAX_RECORDING_SECONDS, _audio_chunks
from pipeline.kp_videos import TELVUE_PLAYER_BASE_URL, TELVUE_PROVIDER, MeetingVideo

TITLE = "KP School Committee Meeting - November 16th, 2026"
URL = f"{TELVUE_PLAYER_BASE_URL}/media/1068802"
TRACK = {"kind": "captions", "file": "/captions/en.vtt", "srclang": "en-US"}
VTT = (
    b"WEBVTT\n\n00:00:00.300 --> 00:00:09.500\n<v Speaker>Opening &amp; votes</v>"
    b"\n\n00:00:09.500 --> 00:00:20.000\nSecond item."
)
SRT = b"1\r\n00:00:00,000 --> 00:00:20,000\r\nEnglish captions.\r\n"


class KPRecordingTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.output = Path(temporary.name)
        self.run = self.output / "runs" / "fixture"
        self.video = MeetingVideo(
            TITLE, "1068802", URL, "2026-11-16", video_provider=TELVUE_PROVIDER
        )
        self.playlist = {
            "title": TITLE,
            "mediaid": "medium/1068802",
            "duration": 20,
            "tracks": [TRACK],
            "file": "https://telvuevod-secure.akamaized.net/master.m3u8",
        }

    def fetch(self, caption, url):
        if url == URL:
            return f"Player.setupData['playlist'] = {json.dumps([self.playlist])};".encode()
        self.assertEqual(url, "https://videoplayer.telvue.com/captions/en.vtt")
        return caption

    def prepare(self, captions=VTT, transcribe=None):
        return prepare_recording(
            self.video,
            self.output,
            self.run,
            fetch=lambda url: self.fetch(captions, url),
            transcribe=transcribe or Mock(side_effect=AssertionError("unexpected audio use")),
        )

    def saved(self, filename):
        return json.loads((self.run / filename).read_text(encoding="utf-8"))

    def test_english_vtt_and_srt_keep_original_cues_and_language_metadata(self):
        for raw in (VTT, SRT):
            with self.subTest(format=raw[:6]):
                source, prompt, coverage = self.prepare(raw)
                self.assertEqual(source.transcript_model, CAPTION_MODEL)
                self.assertIn("Provider captions", coverage[0])
                self.assertEqual((self.run / "captions-0.original").read_bytes(), raw)
                self.assertFalse((self.run / "media").exists())
                attempt = self.saved("source.json")["caption_attempts"][0]
                self.assertEqual(attempt["track"]["srclang"], "en-US")
                self.assertTrue(attempt["accepted"])
                self.assertIsNone(self.saved("source.json")["decoded_audio_seconds"])
                self.assertEqual(load_recording(self.output, source), (source, prompt))
        self.assertEqual(self.saved("transcript.json")["segments"][0]["start"], 0)

    def test_unsafe_partial_and_misaligned_captions_use_full_audio(self):
        self.playlist["duration"] = 121
        worker = Mock(
            return_value={
                "audio_seconds": 121.0,
                "chunks": [
                    {"chunk": "chunk-000.flac", "offset": 0, "duration": 121, "segments": 2}
                ],
                "segments": [
                    {"start": 0.125, "end": 5, "text": "Opening."},
                    {"start": 70, "end": 120, "text": "Closing."},
                ],
            }
        )
        for raw in (b"WEBVTT\n\ntoo short", VTT, VTT.replace(b"00:00:20.000", b"00:02:50.000")):
            with self.subTest(captions=raw[:20]):
                source, segments, coverage = self.prepare(raw, transcribe=worker)
                self.assertEqual(source.transcript_model, "small.en")
                self.assertIn("00:00:05 to 00:01:10", coverage[-1])
                self.assertEqual(self.saved("source.json")["decoded_audio_seconds"], 121)
                self.assertIn("failure", self.saved("source.json")["caption_attempts"][0])
                self.assertEqual(self.saved("transcript.json")["segments"][0]["start"], 0.125)
                self.assertEqual(load_recording(self.output, source), (source, segments))
        self.assertEqual(worker.call_count, 3)
        self.assertTrue(all(call.args[2] == 121 for call in worker.call_args_list))

    def test_player_id_title_date_and_subcommittee_mismatches_hold_without_caption_fetch(self):
        for changes in (
            {"mediaid": "medium/999"},
            {"mediaid": None},
            {"title": TITLE.replace("16th", "17th")},
            {"title": TITLE.replace("Meeting", "Policy Subcommittee Meeting")},
        ):
            with self.subTest(changes=changes), patch.dict(self.playlist, changes):
                with self.assertRaises(RecordingAssociationError):
                    self.prepare()
        self.video = replace(self.video, meeting_date="2026-11-17")
        with self.assertRaises(RecordingAssociationError):
            self.prepare()

    def test_over_limit_and_short_decode_produce_actionable_failure(self):
        self.playlist["duration"] = MAX_RECORDING_SECONDS + 1
        with self.assertRaisesRegex(ValueError, "four hours"):
            self.prepare()
        self.playlist.update(duration=20, tracks=[])
        with self.assertRaisesRegex(ValueError, "differs from TelVue"):
            self.prepare(transcribe=Mock(return_value={"audio_seconds": 15}))
        self.assertFalse((self.run / "transcript.json").exists())
        self.assertEqual(self.saved("source.json")["playlist"]["duration"], 20)

    def test_reuse_rejects_path_escape_and_saved_source_mismatch(self):
        source, _, _ = self.prepare()
        with self.assertRaisesRegex(ValueError, "saved below"):
            load_recording(
                self.output,
                source.model_copy(update={"transcript_path": "runs/../elsewhere/transcript.json"}),
            )
        metadata = self.saved("source.json")
        metadata["playlist"]["mediaid"] = "medium/123"
        (self.run / "source.json").write_text(json.dumps(metadata), encoding="utf-8")
        with self.assertRaises(RecordingAssociationError):
            load_recording(self.output, source)

    def test_worker_checks_manifest_contiguity_and_decoded_coverage(self):
        self.run.mkdir(parents=True)
        media = self.run
        for index in range(2):
            (media / f"chunk-{index:03d}.flac").touch()
        manifest = media / "chunks.csv"
        manifest.write_text(
            "chunk-000.flac,0,600.048\nchunk-001.flac,600.048,700.048\n",
            encoding="utf-8",
        )
        with patch("pipeline.kp_transcribe._decoded_seconds", side_effect=[600.048, 100]):
            chunks, total = _audio_chunks(media, 700)
            self.assertAlmostEqual(total, 700.048)
            self.assertAlmostEqual(chunks[1]["offset"], 600.048)
        with patch("pipeline.kp_transcribe._decoded_seconds", side_effect=[600.048, 94]):
            with self.assertRaisesRegex(ValueError, "incomplete audio"):
                _audio_chunks(media, 700)
        manifest.write_text(
            "chunk-000.flac,0,600.048\nchunk-001.flac,601.048,701.048\n",
            encoding="utf-8",
        )
        with patch("pipeline.kp_transcribe._decoded_seconds", side_effect=[600.048, 100]):
            with self.assertRaisesRegex(ValueError, "Noncontiguous"):
                _audio_chunks(media, 700)
