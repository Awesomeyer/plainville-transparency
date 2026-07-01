from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from pipeline.db import (
    DB,
    count_meeting_videos,
    ensure_body,
    insert_document,
    insert_or_update_meeting_recording,
    insert_or_update_meeting_video,
    insert_source_check_run,
    latest_source_check_by_body,
    list_recording_queue,
    url_already_fetched,
)


class DBInsertQueryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        self.db = DB(str(self.db_path))
        self.db.connect()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def test_connect_creates_schema_and_query_helpers_return_dicts(self) -> None:
        ensure_body(self.db, "Select Board", "Select Board")

        body = self.db.fetchone(
            "SELECT slug, display_name FROM bodies WHERE slug = ?",
            ("Select Board",),
        )
        bodies = self.db.fetchall("SELECT slug FROM bodies ORDER BY slug")

        self.assertEqual(body, {"slug": "Select Board", "display_name": "Select Board"})
        self.assertEqual(bodies, [{"slug": "Select Board"}])

    def test_connect_migrates_existing_summaries_as_digest_sent(self) -> None:
        self.db.close()
        legacy_path = Path(self._tmp.name) / "legacy.db"
        conn = sqlite3.connect(legacy_path)
        conn.executescript(
            """
            CREATE TABLE summaries (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id    INTEGER NOT NULL UNIQUE,
                body_slug      TEXT NOT NULL,
                meeting_date   TEXT,
                summary_text   TEXT NOT NULL,
                model_used     TEXT NOT NULL,
                input_tokens   INTEGER NOT NULL DEFAULT 0,
                output_tokens  INTEGER NOT NULL DEFAULT 0,
                created_at     TEXT NOT NULL DEFAULT (datetime('now'))
            );
            INSERT INTO summaries
                (document_id, body_slug, meeting_date, summary_text, model_used, created_at)
            VALUES
                (
                    1,
                    'Select Board',
                    '2026-05-20',
                    'Existing summary',
                    'test',
                    '2026-05-21 08:00:00'
                );
            """
        )
        conn.commit()
        conn.close()

        migrated = DB(str(legacy_path))
        migrated.connect()
        try:
            row = migrated.fetchone("SELECT digest_sent_at FROM summaries WHERE document_id = 1")
        finally:
            migrated.close()

        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["digest_sent_at"], "2026-05-21 08:00:00")

        self.db = DB(str(self.db_path))
        self.db.connect()

    def test_insert_document_creates_meeting_and_preserves_document_fields(self) -> None:
        ensure_body(self.db, "King Philip School Committee")

        doc_id = insert_document(
            self.db,
            {
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-05-20",
                "doc_type": "Meeting Packet",
                "title": "Policy Subcommittee Agenda",
                "source_url": "https://example.test/kp-policy.pdf",
                "document_format": "text_pdf",
                "content_text": "Policy packet text",
            },
        )

        document = self.db.fetchone(
            """
            SELECT d.id, d.body_slug, d.meeting_id, d.meeting_date, d.doc_type, d.title,
                   d.source_url, d.document_format, d.content_text, d.summarized, d.alerted,
                   m.meeting_date AS joined_meeting_date
            FROM documents d
            JOIN meetings m ON m.id = d.meeting_id
            WHERE d.id = ?
            """,
            (doc_id,),
        )

        self.assertIsNotNone(document)
        assert document is not None
        self.assertEqual(document["body_slug"], "King Philip School Committee")
        self.assertEqual(document["meeting_date"], "2026-05-20")
        self.assertEqual(document["joined_meeting_date"], "2026-05-20")
        self.assertEqual(document["doc_type"], "Meeting Packet")
        self.assertEqual(document["title"], "Policy Subcommittee Agenda")
        self.assertEqual(document["source_url"], "https://example.test/kp-policy.pdf")
        self.assertEqual(document["document_format"], "text_pdf")
        self.assertEqual(document["content_text"], "Policy packet text")
        self.assertEqual(document["summarized"], 0)
        self.assertEqual(document["alerted"], 0)

    def test_insert_document_reuses_existing_meeting_for_same_body_and_date(self) -> None:
        ensure_body(self.db, "Plainville School Committee")

        first_id = insert_document(
            self.db,
            {
                "body_slug": "Plainville School Committee",
                "meeting_date": "2026-05-21",
                "doc_type": "Agenda",
                "source_url": "https://example.test/plainville-agenda",
            },
        )
        second_id = insert_document(
            self.db,
            {
                "body_slug": "Plainville School Committee",
                "meeting_date": "2026-05-21",
                "doc_type": "Minutes",
                "source_url": "https://example.test/plainville-minutes",
            },
        )

        rows = self.db.fetchall(
            "SELECT id, meeting_id FROM documents WHERE id IN (?, ?) ORDER BY id",
            (first_id, second_id),
        )
        meeting_count = self.db.fetchone(
            "SELECT COUNT(*) AS count FROM meetings WHERE body_slug = ? AND meeting_date = ?",
            ("Plainville School Committee", "2026-05-21"),
        )

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["meeting_id"], rows[1]["meeting_id"])
        self.assertEqual(meeting_count, {"count": 1})

    def test_url_already_fetched_tracks_document_source_url(self) -> None:
        ensure_body(self.db, "Planning Board")
        url = "https://example.test/planning-board-agenda"

        self.assertFalse(url_already_fetched(self.db, url))
        insert_document(
            self.db,
            {
                "body_slug": "Planning Board",
                "meeting_date": "2026-05-22",
                "doc_type": "Agenda",
                "source_url": url,
            },
        )

        self.assertTrue(url_already_fetched(self.db, url))

    def test_duplicate_source_url_raises_integrity_error(self) -> None:
        ensure_body(self.db, "Select Board")
        row = {
            "body_slug": "Select Board",
            "meeting_date": "2026-05-23",
            "doc_type": "Agenda",
            "source_url": "https://example.test/select-board-agenda",
        }

        insert_document(self.db, row)

        with self.assertRaises(sqlite3.IntegrityError):
            insert_document(self.db, row)

    def test_insert_or_update_meeting_video_tracks_discovered_video(self) -> None:
        video_id = insert_or_update_meeting_video(
            self.db,
            {
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-03-23",
                "title": "KP School Committee - March 23, 2026",
                "source_url": "https://iframe.dacast.com/vod/account/vod-id",
                "video_provider": "dacast",
                "provider_id": "account-vod-id",
                "thumbnail_url": "https://example.test/thumb.png",
            },
            baseline_seen=True,
        )

        same_id = insert_or_update_meeting_video(
            self.db,
            {
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-03-23",
                "title": "KP School Committee - March 23, 2026 Updated",
                "source_url": "https://iframe.dacast.com/vod/account/vod-id",
                "video_provider": "dacast",
                "provider_id": "account-vod-id",
            },
        )
        row = self.db.fetchone("SELECT * FROM meeting_videos WHERE id = ?", (video_id,))

        self.assertEqual(same_id, video_id)
        self.assertEqual(count_meeting_videos(self.db), 1)
        self.assertEqual(count_meeting_videos(self.db, body_slug="King Philip School Committee"), 1)
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["title"], "KP School Committee - March 23, 2026 Updated")
        self.assertEqual(row["baseline_seen"], 1)

    def test_insert_or_update_meeting_recording_tracks_metadata_without_transcript(self) -> None:
        video_id = insert_or_update_meeting_video(
            self.db,
            {
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-06-15",
                "title": "KP School Committee - June 15, 2026",
                "source_url": "https://videoplayer.telvue.com/player/test/media/1031533",
                "video_provider": "telvue",
                "provider_id": "1031533",
                "thumbnail_url": "https://example.test/thumb.jpg",
            },
        )

        recording_id = insert_or_update_meeting_recording(
            self.db,
            {
                "meeting_video_id": video_id,
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-06-15",
                "title": "KP School Committee - June 15, 2026",
                "provider": "telvue",
                "provider_id": "1031533",
                "page_url": "https://videoplayer.telvue.com/player/test/media/1031533",
                "thumbnail_url": "https://example.test/thumb.jpg",
            },
        )
        same_id = insert_or_update_meeting_recording(
            self.db,
            {
                "meeting_video_id": video_id,
                "body_slug": "King Philip School Committee",
                "meeting_date": "2026-06-15",
                "title": "KP School Committee - June 15, 2026 Updated",
                "provider": "telvue",
                "provider_id": "1031533",
                "page_url": "https://videoplayer.telvue.com/player/test/media/1031533",
            },
        )

        row = self.db.fetchone("SELECT * FROM meeting_recordings WHERE id = ?", (recording_id,))

        self.assertEqual(same_id, recording_id)
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["meeting_video_id"], video_id)
        self.assertEqual(row["title"], "KP School Committee - June 15, 2026 Updated")
        self.assertEqual(row["provider"], "telvue")
        self.assertEqual(row["transcript_status"], "not_started")
        self.assertIsNone(row["playback_url"])
        self.assertIsNone(row["transcript_path"])
        self.assertIsNone(row["summary_path"])

    def test_list_recording_queue_excludes_completed_and_skipped_rows(self) -> None:
        statuses = ("not_started", "queued", "caption_found", "failed", "transcribed", "skipped")
        for status in statuses:
            insert_or_update_meeting_recording(
                self.db,
                {
                    "body_slug": "King Philip School Committee",
                    "meeting_date": "2026-06-15",
                    "title": f"Recording {status}",
                    "provider": "telvue",
                    "provider_id": status,
                    "page_url": f"https://example.test/{status}",
                    "transcript_status": status,
                },
            )

        rows = list_recording_queue(self.db, body_slug="King Philip School Committee")

        self.assertEqual(
            [row["transcript_status"] for row in rows],
            ["failed", "caption_found", "queued", "not_started"],
        )


class SourceCheckRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "source-checks.db"
        self.db = DB(str(self.db_path))
        self.db.connect()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def test_insert_source_check_run_stores_required_and_optional_fields(self) -> None:
        check_id = insert_source_check_run(
            self.db,
            {
                "run_id": "2026-05-17T100000Z",
                "source_key": "select_board_civicplus",
                "scraper_name": "civicplus_plainville",
                "body_slug": "Select Board",
                "check_mode": "recent",
                "status": "partial",
                "started_at": "2026-05-17 10:00:00",
                "finished_at": "2026-05-17 10:00:05",
                "meetings_found": 2,
                "documents_found": 4,
                "documents_inserted": 1,
                "documents_skipped": 3,
                "errors_count": 1,
                "error_summary": "One document failed to insert.",
                "latest_document_date": "2026-05-20",
                "latest_source_url": "https://example.test/select-board",
                "artifact_path": "artifacts/run.json",
            },
        )

        row = self.db.fetchone("SELECT * FROM source_check_runs WHERE id = ?", (check_id,))

        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["run_id"], "2026-05-17T100000Z")
        self.assertEqual(row["source_key"], "select_board_civicplus")
        self.assertEqual(row["scraper_name"], "civicplus_plainville")
        self.assertEqual(row["body_slug"], "Select Board")
        self.assertEqual(row["check_mode"], "recent")
        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["meetings_found"], 2)
        self.assertEqual(row["documents_found"], 4)
        self.assertEqual(row["documents_inserted"], 1)
        self.assertEqual(row["documents_skipped"], 3)
        self.assertEqual(row["errors_count"], 1)
        self.assertEqual(row["error_summary"], "One document failed to insert.")
        self.assertEqual(row["latest_document_date"], "2026-05-20")
        self.assertEqual(row["latest_source_url"], "https://example.test/select-board")
        self.assertEqual(row["artifact_path"], "artifacts/run.json")

    def test_insert_source_check_run_defaults_counts_and_check_mode(self) -> None:
        check_id = insert_source_check_run(
            self.db,
            {
                "run_id": "run-1",
                "source_key": "kp_school_committee",
                "scraper_name": "kingphilip_scraper",
                "body_slug": "King Philip School Committee",
                "status": "success",
            },
        )

        row = self.db.fetchone(
            """
            SELECT check_mode, meetings_found, documents_found, documents_inserted,
                   documents_skipped, errors_count
            FROM source_check_runs
            WHERE id = ?
            """,
            (check_id,),
        )

        self.assertEqual(
            row,
            {
                "check_mode": "recent",
                "meetings_found": 0,
                "documents_found": 0,
                "documents_inserted": 0,
                "documents_skipped": 0,
                "errors_count": 0,
            },
        )

    def test_latest_source_check_by_body_returns_newest_row(self) -> None:
        insert_source_check_run(
            self.db,
            {
                "run_id": "older",
                "source_key": "plainville_school_boarddocs",
                "scraper_name": "boarddocs_plainville",
                "body_slug": "Plainville School Committee",
                "status": "failed",
                "started_at": "2026-05-16 10:00:00",
            },
        )
        newest_id = insert_source_check_run(
            self.db,
            {
                "run_id": "newer",
                "source_key": "plainville_school_boarddocs",
                "scraper_name": "boarddocs_plainville",
                "body_slug": "Plainville School Committee",
                "status": "success",
                "started_at": "2026-05-17 10:00:00",
            },
        )

        row = latest_source_check_by_body(self.db, "Plainville School Committee")

        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["id"], newest_id)
        self.assertEqual(row["run_id"], "newer")
        self.assertEqual(row["status"], "success")

    def test_source_check_constraints_reject_invalid_status_and_mode(self) -> None:
        base = {
            "run_id": "run-1",
            "source_key": "planning_board_civicplus",
            "scraper_name": "civicplus_plainville",
            "body_slug": "Planning Board",
        }

        with self.assertRaises(sqlite3.IntegrityError):
            insert_source_check_run(self.db, {**base, "status": "mysterious"})

        with self.assertRaises(sqlite3.IntegrityError):
            insert_source_check_run(
                self.db,
                {**base, "status": "success", "check_mode": "surprise"},
            )


if __name__ == "__main__":
    unittest.main()
