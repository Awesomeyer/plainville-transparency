from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from pipeline.db import DB, ensure_body, insert_document, insert_source_check_run
from pipeline.status import build_report, main, print_text_report


class StatusReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "status.db"
        self.db = DB(str(self.db_path))
        self.db.connect()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def _insert_document(
        self,
        *,
        body_slug: str,
        meeting_date: str,
        title: str,
        source_url: str,
        fetched_at: str,
        summarized: bool = False,
        alerted: bool = False,
    ) -> int:
        ensure_body(self.db, body_slug)
        doc_id = insert_document(
            self.db,
            {
                "body_slug": body_slug,
                "meeting_date": meeting_date,
                "doc_type": "Agenda",
                "title": title,
                "source_url": source_url,
                "document_format": "html",
            },
        )
        self.db.execute(
            "UPDATE documents SET fetched_at = ?, summarized = ?, alerted = ? WHERE id = ?",
            (fetched_at, int(summarized), int(alerted), doc_id),
        )
        self.db.commit()
        return doc_id

    def test_missing_database_returns_error_report(self) -> None:
        missing_path = Path(self._tmp.name) / "missing.db"

        report = build_report(missing_path, stale_days=7)

        self.assertFalse(report["ok"])
        self.assertEqual(report["db_path"], str(missing_path))
        self.assertEqual(report["error"], "Database file does not exist.")

    def test_build_report_works_without_source_check_runs_table(self) -> None:
        legacy_path = Path(self._tmp.name) / "legacy.db"
        with contextlib.closing(sqlite3.connect(legacy_path)) as conn:
            conn.executescript(
                """
                CREATE TABLE bodies (
                    slug TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    visible INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE meetings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    body_slug TEXT NOT NULL,
                    meeting_date TEXT NOT NULL,
                    UNIQUE (body_slug, meeting_date)
                );
                CREATE TABLE documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    body_slug TEXT NOT NULL,
                    meeting_id INTEGER REFERENCES meetings(id),
                    meeting_date TEXT,
                    doc_type TEXT NOT NULL,
                    title TEXT,
                    source_url TEXT NOT NULL UNIQUE,
                    document_format TEXT NOT NULL DEFAULT 'unknown',
                    fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
                    content_text TEXT,
                    summarized INTEGER NOT NULL DEFAULT 0,
                    alerted INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL UNIQUE REFERENCES documents(id),
                    body_slug TEXT NOT NULL,
                    meeting_date TEXT,
                    summary_text TEXT NOT NULL,
                    model_used TEXT NOT NULL,
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
                """
            )

        report = build_report(legacy_path, stale_days=7)

        self.assertTrue(report["ok"])
        self.assertFalse(report["source_check_evidence_available"])
        self.assertIsNone(report["counts"]["source_check_runs"])

    def test_build_report_summarizes_counts_priority_bodies_and_alert_candidates(self) -> None:
        today = date.today()
        upcoming = today + timedelta(days=2)
        stale = today - timedelta(days=11)

        kp_doc_id = self._insert_document(
            body_slug="King Philip School Committee",
            meeting_date=upcoming.isoformat(),
            title="Policy Subcommittee Agenda",
            source_url="https://example.test/kp-policy",
            fetched_at=f"{today.isoformat()} 09:00:00",
        )
        self.db.execute(
            """
            INSERT INTO summaries (document_id, body_slug, meeting_date, summary_text, model_used)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                kp_doc_id,
                "King Philip School Committee",
                upcoming.isoformat(),
                "Discusses DEI reporting and policy review.",
                "test-model",
            ),
        )
        self.db.execute("UPDATE documents SET summarized = 1 WHERE id = ?", (kp_doc_id,))
        self.db.commit()

        self._insert_document(
            body_slug="Plainville School Committee",
            meeting_date=stale.isoformat(),
            title="Regular Meeting Agenda",
            source_url="https://example.test/plainville-school",
            fetched_at=f"{stale.isoformat()} 09:00:00",
        )

        report = build_report(self.db_path, stale_days=7)

        self.assertTrue(report["ok"])
        self.assertEqual(report["counts"]["bodies"], 2)
        self.assertEqual(report["counts"]["meetings"], 2)
        self.assertEqual(report["counts"]["documents"], 2)
        self.assertEqual(report["counts"]["summaries"], 1)
        self.assertEqual(report["counts"]["unsummarized_documents"], 1)
        self.assertEqual(report["alert_candidates"]["kp_policy_upcoming_unalerted"], 1)
        self.assertEqual(report["alert_candidates"]["dei_crt_mentions"], 1)

        priority_by_slug = {row["body_slug"]: row for row in report["priority_bodies"]}
        self.assertTrue(
            priority_by_slug["King Philip School Committee"]["status"].startswith("recent")
        )
        self.assertEqual(priority_by_slug["King Philip School Committee"]["document_count"], 1)
        self.assertEqual(priority_by_slug["King Philip School Committee"]["summary_count"], 1)
        self.assertEqual(priority_by_slug["King Philip School Committee"]["upcoming_count"], 1)
        self.assertTrue(
            priority_by_slug["Plainville School Committee"]["status"].startswith("stale")
        )
        self.assertEqual(priority_by_slug["Select Board"]["status"], "missing")
        self.assertEqual(priority_by_slug["Planning Board"]["status"], "missing")
        self.assertFalse(priority_by_slug["Planning Board"]["failure_alert_priority"])
        self.assertTrue(report["source_check_evidence_available"])
        self.assertEqual(report["counts"]["source_check_runs"], 0)
        self.assertIsNone(priority_by_slug["King Philip School Committee"]["source_check"])

        command_names = [name for name, _command, _note in report["existing_command_surface"]]
        self.assertIn("tests", command_names)
        self.assertNotIn(
            "No real v3 tests are present; tests/ contains only .gitkeep.",
            report["missing_or_unclear"],
        )
        self.assertNotIn(
            "DEI/CRT alerting and AI-importance alerting are not implemented yet.",
            report["missing_or_unclear"],
        )
        self.assertIn("deferred_future_updates", report)
        self.assertIn("potential future updates", report["deferred_future_updates"][0])
        self.assertTrue(
            any("Minutes-lag tracking" in item for item in report["deferred_future_updates"])
        )

    def test_print_text_report_includes_key_sections(self) -> None:
        report = {
            "ok": True,
            "generated_on": "2026-05-16",
            "db_path": "status.db",
            "counts": {
                "bodies": 1,
                "meetings": 1,
                "documents": 1,
                "summaries": 0,
                "source_check_runs": 1,
                "unsummarized_documents": 1,
                "summaries_created_past_7_days": 0,
            },
            "priority_bodies": [
                {
                    "body_slug": "Select Board",
                    "failure_alert_priority": True,
                    "status": "missing",
                    "source_check": {
                        "status": "failed",
                        "started_at": "2026-05-16 09:00:00",
                        "documents_inserted": 0,
                        "documents_skipped": 0,
                        "errors_count": 1,
                    },
                    "document_count": 0,
                    "summary_count": 0,
                    "latest_fetch": None,
                    "latest_meeting": None,
                    "upcoming_count": 0,
                    "past_week_count": 0,
                    "unsummarized_count": 0,
                }
            ],
            "alert_candidates": {
                "kp_policy_upcoming_unalerted": 0,
                "dei_crt_mentions": 0,
            },
            "newest_documents": [],
            "existing_command_surface": [
                ("tests", "uv run python -m unittest discover -s tests", "Dependency-free tests."),
            ],
            "missing_or_unclear": ["No unified scrape command exists for all priority bodies."],
            "deferred_future_updates": [
                "DEI/CRT and AI-importance alerting are parked as potential future updates.",
                "Minutes-lag tracking is parked until the trial period produces more history.",
            ],
        }

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            print_text_report(report)

        text = output.getvalue()
        self.assertIn("Plainville Transparency v3.5 Status", text)
        self.assertIn("Priority Body Coverage", text)
        self.assertIn("* Select Board [failure-alert]", text)
        self.assertIn("Source check runs:      1", text)
        self.assertIn("source check:    failed at 2026-05-16 09:00:00", text)
        self.assertIn("tests: uv run python -m unittest discover -s tests", text)
        self.assertIn("Deferred Future Updates", text)
        self.assertIn("AI-importance alerting are parked", text)
        self.assertIn("Minutes-lag tracking is parked", text)

    def test_build_report_includes_latest_source_check_health(self) -> None:
        insert_source_check_run(
            self.db,
            {
                "run_id": "older",
                "source_key": "select_board_civicplus",
                "scraper_name": "civicplus_plainville",
                "body_slug": "Select Board",
                "status": "failed",
                "started_at": "2026-05-16 09:00:00",
                "errors_count": 1,
                "error_summary": "Old failure",
            },
        )
        insert_source_check_run(
            self.db,
            {
                "run_id": "newer",
                "source_key": "select_board_civicplus",
                "scraper_name": "civicplus_plainville",
                "body_slug": "Select Board",
                "status": "success",
                "started_at": "2026-05-17 09:00:00",
                "documents_found": 4,
                "documents_inserted": 1,
                "documents_skipped": 3,
                "latest_document_date": "2026-05-20",
            },
        )

        report = build_report(self.db_path, stale_days=7)

        priority_by_slug = {row["body_slug"]: row for row in report["priority_bodies"]}
        source_check = priority_by_slug["Select Board"]["source_check"]
        self.assertIsNotNone(source_check)
        self.assertEqual(source_check["run_id"], "newer")
        self.assertEqual(source_check["status"], "success")
        self.assertEqual(source_check["documents_found"], 4)
        self.assertEqual(source_check["documents_inserted"], 1)
        self.assertEqual(source_check["documents_skipped"], 3)
        self.assertEqual(source_check["latest_document_date"], "2026-05-20")
        self.assertEqual(report["counts"]["source_check_runs"], 2)
        self.assertNotIn(
            "No source_check_runs evidence exists yet; source failure status is "
            "inferred from DB recency.",
            report["missing_or_unclear"],
        )

    def test_main_can_emit_json_for_temp_database(self) -> None:
        self._insert_document(
            body_slug="Select Board",
            meeting_date=date.today().isoformat(),
            title="Select Board Agenda",
            source_url="https://example.test/select-json",
            fetched_at=f"{date.today().isoformat()} 09:00:00",
        )

        output = io.StringIO()
        with (
            mock.patch(
                "sys.argv",
                ["status", "--db-path", str(self.db_path), "--json"],
            ),
            contextlib.redirect_stdout(output),
        ):
            main()

        parsed = json.loads(output.getvalue())
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["counts"]["documents"], 1)


if __name__ == "__main__":
    unittest.main()
