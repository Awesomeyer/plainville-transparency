from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pipeline.early_read import SAMPLE_FRACTIONS, _render, generate_kp_video_early_read


class _Response:
    def __init__(self, text: str) -> None:
        self.text = text

    def raise_for_status(self) -> None:
        return None


class _Session:
    def __init__(self) -> None:
        self.responses = [
            _Response(
                "<script>Player.setupData['playlist'] = "
                '[{"file":"https://media.test/master.m3u8","duration":1200}];</script>'
            ),
            _Response(
                "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=200000\nlow/index.m3u8\n"
                "#EXT-X-STREAM-INF:BANDWIDTH=500000\nhigh/index.m3u8\n"
            ),
        ]
        self.urls: list[str] = []

    def get(self, url: str, timeout: int) -> _Response:
        self.urls.append(url)
        return self.responses.pop(0)


class _Model:
    def transcribe(self, path: str, **kwargs):
        stem = Path(path).stem
        segments = [
            SimpleNamespace(start=0.0, end=4.0, text=f"Motion and budget discussion {stem}")
        ]
        return iter(segments), SimpleNamespace(language="en")


class EarlyReadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.video = {
            "id": 7,
            "body_slug": "King Philip School Committee",
            "meeting_date": "2026-09-14",
            "title": "KP School Committee - September 14, 2026",
            "source_url": "https://videoplayer.telvue.com/player/test/media/2000000",
            "video_provider": "telvue",
            "provider_id": "2000000",
        }

    def test_generate_creates_private_sampled_artifacts_and_reuses_them(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = _Session()
            runner = mock.Mock()
            model_factory = mock.Mock(return_value=_Model())

            result = generate_kp_video_early_read(
                self.video,
                artifact_root=tmp,
                session=session,
                ffmpeg_exe="ffmpeg-test",
                runner=runner,
                model_factory=model_factory,
            )

            assert result is not None
            self.assertEqual(result.sample_count, len(SAMPLE_FRACTIONS))
            self.assertFalse(result.reused)
            self.assertIn("## Recording provenance", result.markdown)
            self.assertIn("- Body: King Philip School Committee", result.markdown)
            self.assertIn("- Meeting date: 2026-09-14", result.markdown)
            self.assertIn("- Title: KP School Committee - September 14, 2026", result.markdown)
            self.assertIn("- Source: https://videoplayer.telvue.com/", result.markdown)
            self.assertIn(
                "| Timestamp | Agenda label | Notes | Confidence in notes |",
                result.markdown,
            )
            self.assertIn("<h3>Recording provenance</h3>", result.html)
            self.assertIn("<th>Timestamp</th>", result.html)
            self.assertIn("<th>Agenda label</th>", result.html)
            self.assertIn("<th>Notes</th>", result.html)
            self.assertIn("<th>Confidence in notes</th>", result.html)
            self.assertIn("The sample appears to include motion or vote language.", result.markdown)
            self.assertNotIn("Motion and budget discussion", result.markdown)
            self.assertNotIn("Sampled signals", result.html)
            self.assertNotIn("Backend", result.html)
            self.assertNotIn("Generated:", result.markdown)
            self.assertEqual(runner.call_count, len(SAMPLE_FRACTIONS))
            self.assertEqual(model_factory.call_count, 1)
            self.assertTrue(Path(result.markdown_path).exists())
            self.assertTrue(Path(result.html_path).exists())

            reused = generate_kp_video_early_read(self.video, artifact_root=tmp)

            assert reused is not None
            self.assertTrue(reused.reused)
            self.assertEqual(reused.html, result.html)

    def test_render_uses_packet_shell_observation_as_notes(self) -> None:
        markdown, html = _render(
            self.video,
            [
                {
                    "start_seconds": 0,
                    "end_seconds": 120,
                    "transcript": "Raw transcript text that should not appear in the digest.",
                    "observation_inference": "The committee discusses proposed handbook changes.",
                    "confidence": "High",
                }
            ],
        )

        self.assertIn("The committee discusses proposed handbook changes.", markdown)
        self.assertIn("The committee discusses proposed handbook changes.", html)
        self.assertIn("| High |", markdown)
        self.assertNotIn("Raw transcript text", markdown)

    def test_non_kp_or_non_telvue_video_is_not_processed(self) -> None:
        for field, value in (("body_slug", "Select Board"), ("video_provider", "northtv")):
            video = {**self.video, field: value}
            self.assertIsNone(generate_kp_video_early_read(video))


if __name__ == "__main__":
    unittest.main()
