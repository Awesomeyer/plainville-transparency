from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pipeline.db import (
    DB,
    ensure_body,
    insert_document,
    insert_or_update_meeting_video,
)
from pipeline.digest import EmailConfig, build_weekly_digest_preview, main, send_weekly_digest


class DigestDryRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "digest.db"
        self.db = DB(str(self.db_path))
        self.db.connect()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def _insert_summary(self, body_slug: str = "Select Board", title: str | None = None) -> int:
        ensure_body(self.db, body_slug)
        doc_id = insert_document(
            self.db,
            {
                "body_slug": body_slug,
                "meeting_date": "2026-06-01",
                "doc_type": "Agenda",
                "title": title or f"{body_slug} Public Hearing",
                "source_url": f"https://example.test/{body_slug.lower().replace(' ', '-')}",
                "document_format": "html",
            },
        )
        cur = self.db.execute(
            """
            INSERT INTO summaries (document_id, body_slug, meeting_date, summary_text, model_used)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                doc_id,
                body_slug,
                "2026-06-01",
                f"The {body_slug} discussed a **public hearing** and budget impacts.",
                "test-model",
            ),
        )
        self.db.execute("UPDATE documents SET summarized = 1 WHERE id = ?", (doc_id,))
        self.db.commit()
        return int(cur.lastrowid)

    def _insert_policy_doc(self) -> int:
        ensure_body(self.db, "King Philip School Committee")
        return insert_document(
            self.db,
            {
                "body_slug": "King Philip School Committee",
                "meeting_date": (date.today() + timedelta(days=2)).isoformat(),
                "doc_type": "Meeting Packet",
                "title": "Policy Subcommittee Agenda",
                "source_url": "https://example.test/kp-policy",
                "document_format": "text_pdf",
            },
        )

    def test_digest_dry_run_requires_no_gmail_config_and_sends_nothing(self) -> None:
        summary_id = self._insert_summary()

        with (
            mock.patch.dict("os.environ", {}, clear=True),
            mock.patch(
                "sys.argv",
                ["digest", "--db-path", str(self.db_path), "--digest-only", "--dry-run"],
            ),
            mock.patch("pipeline.digest._send_email") as send_email,
            contextlib.redirect_stdout(io.StringIO()),
            self.assertLogs("pipeline.digest", level="INFO") as logs,
        ):
            main()

        send_email.assert_not_called()
        text = "\n".join(logs.output)
        self.assertIn("Digest: 1 summary/summaries and 0 video(s) to include", text)
        self.assertIn("[dry-run] Would send digest", text)
        row = self.db.fetchone("SELECT digest_sent_at FROM summaries WHERE id = ?", (summary_id,))
        self.assertIsNotNone(row)
        assert row is not None
        self.assertIsNone(row["digest_sent_at"])

    def test_digest_dry_run_does_not_process_kp_video_media(self) -> None:
        insert_or_update_meeting_video(
            self.db,
            {
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-09-14",
                "title": "KP School Committee - September 14, 2026",
                "source_url": "https://videoplayer.telvue.com/player/test/media/2000000",
                "video_provider": "telvue",
                "provider_id": "2000000",
            },
        )
        generator = mock.Mock()
        config = EmailConfig("test@example.invalid", "test", "test@example.invalid")

        with mock.patch("pipeline.digest._send_email") as send_email:
            send_weekly_digest(
                self.db,
                config,
                dry_run=True,
                early_read_generator=generator,
            )

        generator.assert_not_called()
        send_email.assert_not_called()

    def test_digest_preview_writes_same_rendered_html_without_sending(self) -> None:
        self._insert_summary()
        preview_path = Path(self._tmp.name) / "digest-preview.html"
        expected = build_weekly_digest_preview(self.db)
        assert expected is not None

        with (
            mock.patch.dict("os.environ", {}, clear=True),
            mock.patch(
                "sys.argv",
                [
                    "digest",
                    "--db-path",
                    str(self.db_path),
                    "--digest-only",
                    "--dry-run",
                    "--preview-html",
                    str(preview_path),
                ],
            ),
            mock.patch("pipeline.digest._send_email") as send_email,
            contextlib.redirect_stdout(io.StringIO()),
            self.assertLogs("pipeline.digest", level="INFO") as logs,
        ):
            main()

        send_email.assert_not_called()
        self.assertEqual(preview_path.read_text(encoding="utf-8"), expected.html)
        self.assertIn("Digest HTML preview written", "\n".join(logs.output))
        self.assertIn("Select Board Public Hearing", expected.html)
        self.assertIn("<h2>At a Glance</h2>", expected.html)
        self.assertIn("<h2>Upcoming</h2>", expected.html)
        self.assertIn("<h2>Recent Updates</h2>", expected.html)
        self.assertIn("<h2>Full Details</h2>", expected.html)
        self.assertIn("<strong>public hearing</strong>", expected.html)
        self.assertNotIn("{{", expected.html)
        self.assertNotIn("}}", expected.html)

    def test_digest_preview_includes_only_priority_summary_bodies(self) -> None:
        self._insert_summary("King Philip School Committee", "KP Meeting Packet")
        self._insert_summary("Plainville School Committee", "Plainville School Agenda")
        self._insert_summary("Select Board", "Select Board Agenda")
        self._insert_summary("Planning Board", "Planning Board Hearing")
        self._insert_summary("Conservation Commission", "Conservation Agenda")

        preview = build_weekly_digest_preview(self.db)

        assert preview is not None
        self.assertEqual(preview.summary_count, 4)
        self.assertEqual(preview.body_count, 4)
        self.assertIn("KP Meeting Packet", preview.html)
        self.assertIn("Plainville School Agenda", preview.html)
        self.assertIn("Select Board Agenda", preview.html)
        self.assertIn("Planning Board Hearing", preview.html)
        self.assertNotIn("Conservation Agenda", preview.html)

    def test_digest_includes_new_nonbaseline_meeting_videos(self) -> None:
        insert_or_update_meeting_video(
            self.db,
            {
                "body_slug": "Select Board",
                "meeting_date": "2026-05-26",
                "title": "Plainville Select Board 5-26-26",
                "source_url": (
                    "https://plainville.northtv.net/plainville-select-board/"
                    "plainville-select-board-5-26-26"
                ),
                "video_provider": "northtv",
                "provider_id": "plainville-select-board:plainville-select-board-5-26-26",
            },
        )

        preview = build_weekly_digest_preview(self.db)

        assert preview is not None
        self.assertEqual(preview.summary_count, 0)
        self.assertEqual(preview.video_count, 1)
        self.assertIn("<h2>New Meeting Videos</h2>", preview.html)
        self.assertIn("<strong>Select Board</strong>", preview.html)
        self.assertIn("Plainville Select Board 5-26-26", preview.html)
        self.assertIn("https://plainville.northtv.net/plainville-select-board/", preview.html)

    def test_digest_excludes_baseline_kp_videos(self) -> None:
        insert_or_update_meeting_video(
            self.db,
            {
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-03-23",
                "title": "KP School Committee - March 23, 2026",
                "source_url": "https://iframe.dacast.com/vod/account/baseline",
                "video_provider": "dacast",
                "provider_id": "account-vod-baseline",
            },
            baseline_seen=True,
        )

        self.assertIsNone(build_weekly_digest_preview(self.db))

    def test_digest_excludes_sent_summaries(self) -> None:
        summary_id = self._insert_summary("Planning Board", "Planning Board Hearing")
        self.db.execute(
            "UPDATE summaries SET digest_sent_at = datetime('now') WHERE id = ?",
            (summary_id,),
        )
        self.db.commit()

        self.assertIsNone(build_weekly_digest_preview(self.db))

    def test_sent_digest_marks_included_summaries(self) -> None:
        summary_id = self._insert_summary("Planning Board", "Planning Board Hearing")
        config = EmailConfig(
            gmail_user="test@example.invalid",
            gmail_app_password="test",
            alert_email="test@example.invalid",
        )

        with mock.patch("pipeline.digest._send_email") as send_email:
            send_weekly_digest(self.db, config)

        send_email.assert_called_once()
        row = self.db.fetchone(
            "SELECT digest_sent_at FROM summaries WHERE id = ?",
            (summary_id,),
        )
        self.assertIsNotNone(row)
        assert row is not None
        self.assertIsNotNone(row["digest_sent_at"])
        self.assertIsNone(build_weekly_digest_preview(self.db))

    def test_sent_digest_includes_automatic_early_read_and_marks_video(self) -> None:
        video_id = insert_or_update_meeting_video(
            self.db,
            {
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-03-23",
                "title": "KP School Committee - March 23, 2026",
                "source_url": "https://videoplayer.telvue.com/player/test/media/1031533",
                "video_provider": "telvue",
                "provider_id": "1031533",
            },
        )
        config = EmailConfig(
            gmail_user="test@example.invalid",
            gmail_app_password="test",
            alert_email="test@example.invalid",
        )

        early_read = SimpleNamespace(
            html=(
                "<div><h3>Recording provenance</h3>"
                "<p>KP School Committee - March 23, 2026</p>"
                "<table><th>Confidence in notes</th></table></div>"
            )
        )
        generator = mock.Mock(return_value=early_read)
        with mock.patch("pipeline.digest._send_email") as send_email:
            send_weekly_digest(self.db, config, early_read_generator=generator)

        send_email.assert_called_once()
        sent_html = send_email.call_args.args[2]
        self.assertIn("Recording provenance", sent_html)
        self.assertIn("Confidence in notes", sent_html)
        self.assertIn("KP School Committee - March 23, 2026", sent_html)
        self.assertEqual(sent_html.count("KP School Committee - March 23, 2026"), 1)
        generator.assert_called_once()
        row = self.db.fetchone(
            "SELECT digest_sent_at FROM meeting_videos WHERE id = ?",
            (video_id,),
        )
        self.assertIsNotNone(row)
        assert row is not None
        self.assertIsNotNone(row["digest_sent_at"])
        self.assertIsNone(build_weekly_digest_preview(self.db))

    def test_early_read_failure_still_sends_video_link(self) -> None:
        insert_or_update_meeting_video(
            self.db,
            {
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-09-14",
                "title": "KP School Committee - September 14, 2026",
                "source_url": "https://videoplayer.telvue.com/player/test/media/2000000",
                "video_provider": "telvue",
                "provider_id": "2000000",
            },
        )
        config = EmailConfig("test@example.invalid", "test", "test@example.invalid")

        with (
            mock.patch("pipeline.digest._send_email") as send_email,
            self.assertLogs("pipeline.digest", level="ERROR") as logs,
        ):
            send_weekly_digest(
                self.db,
                config,
                early_read_generator=mock.Mock(side_effect=RuntimeError("test failure")),
            )

        send_email.assert_called_once()
        self.assertIn("KP School Committee - September 14, 2026", send_email.call_args.args[2])
        self.assertIn("sending video link without it", "\n".join(logs.output))

    def test_alert_dry_run_requires_no_gmail_config_and_does_not_mark_alerted(self) -> None:
        doc_id = self._insert_policy_doc()

        with (
            mock.patch.dict("os.environ", {}, clear=True),
            mock.patch(
                "sys.argv",
                ["digest", "--db-path", str(self.db_path), "--alert-only", "--dry-run"],
            ),
            mock.patch("pipeline.digest._send_email") as send_email,
            contextlib.redirect_stdout(io.StringIO()),
            self.assertLogs("pipeline.digest", level="INFO") as logs,
        ):
            main()

        send_email.assert_not_called()
        self.assertIn("[dry-run] Would send KP alert", "\n".join(logs.output))
        self.assertEqual(
            self.db.fetchone("SELECT alerted FROM documents WHERE id = ?", (doc_id,)),
            {"alerted": 0},
        )


if __name__ == "__main__":
    unittest.main()
