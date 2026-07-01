from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from pipeline import kingphilip_scraper, scheduler, source_check, source_import
from pipeline.civicplus_scraper import CivicPlusScraper, MeetingRecord
from pipeline.db import get_db
from pipeline.source_checks import SourceCheckResult, check_mode, source_key


class SourceCheckHelperTests(unittest.TestCase):
    def test_check_mode_matches_run_shape(self) -> None:
        self.assertEqual(check_mode(dry_run=True), "dry_run")
        self.assertEqual(check_mode(recent_only=True), "recent")
        self.assertEqual(check_mode(), "full")

    def test_source_key_normalizes_scraper_and_body(self) -> None:
        self.assertEqual(
            source_key("civicplus_plainville", "Select Board"),
            "civicplus_plainville_select_board",
        )

    def test_result_finish_marks_partial_when_errors_follow_source_data(self) -> None:
        result = SourceCheckResult(
            run_id="run-1",
            source_key="kp",
            scraper_name="kingphilip_scraper",
            body_slug="King Philip School Committee",
        )
        result.note_document(
            meeting_date="2026-05-20",
            source_url="https://example.test/newer.pdf",
        )
        result.note_document(
            meeting_date="2026-05-19",
            source_url="https://example.test/older.pdf",
        )
        result.errors.append("insert failed")

        row = result.finish().to_row()

        self.assertEqual(row["status"], "partial")
        self.assertEqual(row["documents_found"], 2)
        self.assertEqual(row["errors_count"], 1)
        self.assertEqual(row["latest_document_date"], "2026-05-20")
        self.assertEqual(row["latest_source_url"], "https://example.test/newer.pdf")


class ScraperSourceCheckTests(unittest.TestCase):
    def test_civicplus_records_priority_body_source_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "civicplus.db"
            db = get_db(str(db_path))
            try:
                scraper = CivicPlusScraper(db=db, rate_limit_s=0, recent_only=True)
                meeting = MeetingRecord(
                    category_name="Select Board",
                    meeting_date=date(2026, 5, 20),
                    agenda_url="https://example.test/select-agenda",
                    agenda_title="Select Board Regular Meeting",
                    minutes_url=None,
                    minutes_title=None,
                )
                scraper.stats.meetings_found = 1
                scraper._body_stats("Select Board").meetings_found = 1
                scraper._insert_record(
                    meeting,
                    "Agenda",
                    "https://example.test/select-agenda",
                    "Select Board Regular Meeting",
                )

                results = scraper.record_source_checks(run_id="run-1")

                rows = db.fetchall(
                    """
                    SELECT run_id, body_slug, check_mode, status, documents_found,
                           documents_inserted
                    FROM source_check_runs
                    ORDER BY body_slug
                    """
                )
            finally:
                db.close()

        by_body = {row["body_slug"]: row for row in rows}
        result_by_body = {result.body_slug: result for result in results}
        self.assertEqual(by_body["Select Board"]["run_id"], "run-1")
        self.assertEqual(by_body["Select Board"]["check_mode"], "recent")
        self.assertEqual(by_body["Select Board"]["status"], "success")
        self.assertEqual(by_body["Select Board"]["documents_found"], 1)
        self.assertEqual(by_body["Select Board"]["documents_inserted"], 1)
        self.assertIn("Planning Board", by_body)
        self.assertEqual(result_by_body["Select Board"].run_id, "run-1")
        self.assertEqual(result_by_body["Select Board"].documents_found, 1)

    def test_civicplus_body_filter_skips_shared_notice_for_other_body(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "civicplus.db"
            db = get_db(str(db_path))
            try:
                scraper = CivicPlusScraper(
                    db=db,
                    rate_limit_s=0,
                    body_filter="Select Board",
                    recent_only=True,
                )
                meeting = MeetingRecord(
                    category_name="Select Board",
                    meeting_date=date(2026, 6, 1),
                    agenda_url="https://example.test/planning-agenda",
                    agenda_title="Planning Board Public Hearing - 119 Washington St.",
                    minutes_url=None,
                    minutes_title=None,
                )

                scraper._insert_record(
                    meeting,
                    "Agenda",
                    "https://example.test/planning-agenda",
                    "Planning Board Public Hearing - 119 Washington St.",
                )
                results = scraper.source_check_results(run_id="run-1")

                document_count = db.fetchone("SELECT COUNT(*) AS count FROM documents")
            finally:
                db.close()

        self.assertEqual(document_count, {"count": 0})
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].body_slug, "Select Board")
        self.assertEqual(results[0].documents_found, 0)
        self.assertEqual(results[0].documents_inserted, 0)

    def test_civicplus_recent_only_scopes_current_year_to_selected_category(self) -> None:
        html = """
        <html><body>
          <div id="cat43">
            <h2>Select Board</h2>
            <a onclick="changeYear(2026, 43)">2026</a>
            <table>
              <tr class="catAgendaRow">
                <td>
                  <h3><strong aria-label="Agenda for May 18, 2026">May 18, 2026</strong></h3>
                  <p><a href="/AgendaCenter/ViewFile/Agenda/_05182026-1942">
                    Select Board Regular Meeting
                  </a></p>
                </td>
              </tr>
            </table>
          </div>
          <div id="cat99">
            <h2>Planning Board</h2>
            <a onclick="changeYear(2026, 99)">2026</a>
            <table>
              <tr class="catAgendaRow">
                <td>
                  <h3><strong aria-label="Agenda for June 1, 2026">June 1, 2026</strong></h3>
                  <p><a href="/AgendaCenter/ViewFile/Agenda/_06012026-999">
                    Planning Board Public Hearing
                  </a></p>
                </td>
              </tr>
            </table>
          </div>
        </body></html>
        """

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "civicplus.db"
            db = get_db(str(db_path))
            try:
                scraper = CivicPlusScraper(
                    db=db,
                    rate_limit_s=0,
                    dry_run=True,
                    body_filter="Select Board",
                    recent_only=True,
                )
                with (
                    mock.patch.object(scraper, "fetch_index_page", return_value=html),
                    mock.patch.object(scraper, "fetch_year_html") as fetch_year_html,
                ):
                    scraper.run()
                    results = scraper.source_check_results(run_id="run-1")
            finally:
                db.close()

        fetch_year_html.assert_not_called()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].body_slug, "Select Board")
        self.assertEqual(results[0].documents_found, 1)
        self.assertEqual(results[0].documents_inserted, 1)
        self.assertEqual(results[0].latest_document_date, "2026-05-18")

    def test_kingphilip_live_run_records_source_check_without_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "kp.db"
            links = [
                {
                    "url": "https://example.test/kp-agenda.pdf",
                    "title": "May 20, 2026 Agenda",
                    "doc_type": "Meeting Packet",
                    "meeting_date": date(2026, 5, 20),
                }
            ]

            with (
                mock.patch("pipeline.kingphilip_scraper._fetch", return_value="<html></html>"),
                mock.patch("pipeline.kingphilip_scraper.parse_document_links", return_value=links),
                mock.patch("pipeline.kingphilip_scraper.time.sleep"),
            ):
                result = kingphilip_scraper.run(db_path=str(db_path), recent_only=True)

            db = get_db(str(db_path))
            try:
                row = db.fetchone(
                    """
                    SELECT body_slug, check_mode, status, documents_found,
                           documents_inserted, latest_document_date
                    FROM source_check_runs
                    """
                )
            finally:
                db.close()

        self.assertEqual(result.status, "success")
        self.assertIsNotNone(row)
        assert row is not None
        self.assertEqual(row["body_slug"], "King Philip School Committee")
        self.assertEqual(row["check_mode"], "recent")
        self.assertEqual(row["status"], "success")
        self.assertEqual(row["documents_found"], 1)
        self.assertEqual(row["documents_inserted"], 1)
        self.assertEqual(row["latest_document_date"], "2026-05-20")


class SourceCheckCommandTests(unittest.TestCase):
    def test_run_source_checks_writes_dry_run_evidence_without_document_inserts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "source-check.db"

            boarddocs_result = SourceCheckResult(
                run_id="ignored",
                source_key="boarddocs_plainville_plainville_school_committee",
                scraper_name="boarddocs_plainville",
                body_slug="Plainville School Committee",
                check_mode="dry_run",
                meetings_found=1,
                documents_found=1,
            ).finish()
            kp_result = SourceCheckResult(
                run_id="ignored",
                source_key="kingphilip_scraper_king_philip_school_committee",
                scraper_name="kingphilip_scraper",
                body_slug="King Philip School Committee",
                check_mode="dry_run",
                meetings_found=1,
                documents_found=1,
            ).finish()

            with (
                mock.patch("pipeline.source_check.make_run_id", return_value="run-1"),
                mock.patch(
                    "pipeline.source_check.boarddocs_scraper.run",
                    return_value=boarddocs_result,
                ) as boarddocs_run,
                mock.patch(
                    "pipeline.source_check.kingphilip_scraper.run",
                    return_value=kp_result,
                ) as kp_run,
            ):
                results = source_check.run_source_checks(
                    db_path=str(db_path),
                    bodies=[
                        "Plainville School Committee",
                        "King Philip School Committee",
                    ],
                )

            db = get_db(str(db_path))
            try:
                rows = db.fetchall(
                    """
                    SELECT run_id, body_slug, check_mode, status
                    FROM source_check_runs
                    ORDER BY body_slug
                    """
                )
                documents = db.fetchone("SELECT COUNT(*) AS count FROM documents")
            finally:
                db.close()

        self.assertEqual(len(results), 2)
        boarddocs_run.assert_called_once()
        kp_run.assert_called_once()
        self.assertEqual(documents, {"count": 0})
        self.assertEqual(
            rows,
            [
                {
                    "run_id": "ignored",
                    "body_slug": "King Philip School Committee",
                    "check_mode": "dry_run",
                    "status": "success",
                },
                {
                    "run_id": "ignored",
                    "body_slug": "Plainville School Committee",
                    "check_mode": "dry_run",
                    "status": "success",
                },
            ],
        )

    def test_civicplus_body_check_records_only_requested_body(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "source-check.db"
            planning = SourceCheckResult(
                run_id="run-1",
                source_key="civicplus_plainville_planning_board",
                scraper_name="civicplus_plainville",
                body_slug="Planning Board",
                check_mode="dry_run",
                documents_found=1,
            ).finish()

            with (
                mock.patch("pipeline.source_check.make_run_id", return_value="run-1"),
                mock.patch("pipeline.source_check.CivicPlusScraper") as scraper_cls,
            ):
                scraper = scraper_cls.return_value
                scraper.stats.errors = []
                scraper.source_check_results.return_value = [planning]

                results = source_check.run_source_checks(
                    db_path=str(db_path),
                    bodies=["Select Board"],
                )

            db = get_db(str(db_path))
            try:
                rows = db.fetchall(
                    "SELECT body_slug, documents_found FROM source_check_runs ORDER BY body_slug"
                )
            finally:
                db.close()

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].body_slug, "Select Board")
        self.assertEqual(results[0].documents_found, 0)
        self.assertEqual(rows, [{"body_slug": "Select Board", "documents_found": 0}])


class SourceImportCommandTests(unittest.TestCase):
    def test_run_source_import_calls_importable_recent_scrapers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "source-import.db"
            boarddocs_result = SourceCheckResult(
                run_id="run-1",
                source_key="boarddocs_plainville_plainville_school_committee",
                scraper_name="boarddocs_plainville",
                body_slug="Plainville School Committee",
                check_mode="recent",
                documents_inserted=1,
            ).finish()
            kp_result = SourceCheckResult(
                run_id="run-1",
                source_key="kingphilip_scraper_king_philip_school_committee",
                scraper_name="kingphilip_scraper",
                body_slug="King Philip School Committee",
                check_mode="recent",
                documents_inserted=2,
            ).finish()

            with (
                mock.patch("pipeline.source_import.make_run_id", return_value="run-1"),
                mock.patch(
                    "pipeline.source_import.boarddocs_scraper.run",
                    return_value=boarddocs_result,
                ) as boarddocs_run,
                mock.patch(
                    "pipeline.source_import.kingphilip_scraper.run",
                    return_value=kp_result,
                ) as kp_run,
            ):
                results = source_import.run_source_import(
                    db_path=str(db_path),
                    bodies=[
                        "Plainville School Committee",
                        "King Philip School Committee",
                    ],
                )

        self.assertEqual(results, [boarddocs_result, kp_result])
        boarddocs_run.assert_called_once_with(
            db_path=str(db_path),
            recent_only=True,
            run_id="run-1",
        )
        kp_run.assert_called_once_with(
            db_path=str(db_path),
            recent_only=True,
            run_id="run-1",
        )

    def test_run_source_import_returns_recorded_civicplus_results(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "source-import.db"
            select_result = SourceCheckResult(
                run_id="run-1",
                source_key="civicplus_plainville_select_board",
                scraper_name="civicplus_plainville",
                body_slug="Select Board",
                check_mode="recent",
                documents_found=1,
                documents_inserted=1,
            ).finish()
            planning_result = SourceCheckResult(
                run_id="run-1",
                source_key="civicplus_plainville_planning_board",
                scraper_name="civicplus_plainville",
                body_slug="Planning Board",
                check_mode="recent",
                documents_found=1,
            ).finish()

            with (
                mock.patch("pipeline.source_import.make_run_id", return_value="run-1"),
                mock.patch("pipeline.source_import.CivicPlusScraper") as scraper_cls,
            ):
                scraper = scraper_cls.return_value
                scraper.record_source_checks.return_value = [select_result, planning_result]

                results = source_import.run_source_import(
                    db_path=str(db_path),
                    bodies=["Select Board"],
                )

        self.assertEqual(results, [select_result])
        scraper.run.assert_called_once()
        scraper.record_source_checks.assert_called_once_with(run_id="run-1")


class SchedulerSourceCheckTests(unittest.TestCase):
    def test_phase_scrape_returns_all_recorded_source_check_results(self) -> None:
        boarddocs_result = SourceCheckResult(
            run_id="run-1",
            source_key="boarddocs_plainville_plainville_school_committee",
            scraper_name="boarddocs_plainville",
            body_slug="Plainville School Committee",
        ).finish()
        select_result = SourceCheckResult(
            run_id="run-1",
            source_key="civicplus_plainville_select_board",
            scraper_name="civicplus_plainville",
            body_slug="Select Board",
        ).finish()
        planning_result = SourceCheckResult(
            run_id="run-1",
            source_key="civicplus_plainville_planning_board",
            scraper_name="civicplus_plainville",
            body_slug="Planning Board",
        ).finish()
        kp_result = SourceCheckResult(
            run_id="run-1",
            source_key="kingphilip_scraper_king_philip_school_committee",
            scraper_name="kingphilip_scraper",
            body_slug="King Philip School Committee",
        ).finish()
        db = mock.Mock()

        with (
            mock.patch("pipeline.scheduler.make_run_id", return_value="run-1"),
            mock.patch("pipeline.scheduler.get_db", return_value=db),
            mock.patch(
                "pipeline.scheduler.boarddocs_scraper.run",
                return_value=boarddocs_result,
            ) as boarddocs_run,
            mock.patch("pipeline.scheduler.CivicPlusScraper") as scraper_cls,
            mock.patch(
                "pipeline.scheduler.kingphilip_scraper.run",
                return_value=kp_result,
            ) as kp_run,
        ):
            select_scraper = mock.Mock()
            select_scraper.record_source_checks.return_value = [select_result]
            planning_scraper = mock.Mock()
            planning_scraper.record_source_checks.return_value = [planning_result]
            scraper_cls.side_effect = [select_scraper, planning_scraper]

            results = scheduler._phase_scrape()

        self.assertEqual(results, [boarddocs_result, select_result, planning_result, kp_result])
        boarddocs_run.assert_called_once_with(
            db_path=scheduler._DB_PATH,
            recent_only=True,
            run_id="run-1",
        )
        self.assertEqual(
            scraper_cls.call_args_list,
            [
                mock.call(db=db, body_filter="Select Board", recent_only=True),
                mock.call(db=db, body_filter="Planning Board", recent_only=True),
            ],
        )
        select_scraper.run.assert_called_once()
        select_scraper.record_source_checks.assert_called_once_with(run_id="run-1")
        planning_scraper.run.assert_called_once()
        planning_scraper.record_source_checks.assert_called_once_with(run_id="run-1")
        kp_run.assert_called_once_with(
            db_path=scheduler._DB_PATH,
            recent_only=True,
            run_id="run-1",
        )
        db.close.assert_called_once()

    def test_phase_summarize_processes_only_scheduled_priority_bodies(self) -> None:
        db = mock.Mock()

        with (
            mock.patch("pipeline.scheduler.get_db", return_value=db),
            mock.patch("pipeline.scheduler.run_summarizer") as run_summarizer,
        ):
            scheduler._phase_summarize()

        self.assertEqual(
            run_summarizer.call_args_list,
            [
                mock.call(
                    db,
                    body_slug="King Philip School Committee",
                    limit=scheduler._SUMMARIZE_LIMIT,
                    fetched_within_days=scheduler._SCHEDULED_SUMMARIZE_RETRY_DAYS,
                ),
                mock.call(
                    db,
                    body_slug="Plainville School Committee",
                    limit=scheduler._SUMMARIZE_LIMIT,
                    fetched_within_days=scheduler._SCHEDULED_SUMMARIZE_RETRY_DAYS,
                ),
                mock.call(
                    db,
                    body_slug="Select Board",
                    limit=scheduler._SUMMARIZE_LIMIT,
                    fetched_within_days=scheduler._SCHEDULED_SUMMARIZE_RETRY_DAYS,
                ),
                mock.call(
                    db,
                    body_slug="Planning Board",
                    limit=scheduler._SUMMARIZE_LIMIT,
                    fetched_within_days=scheduler._SCHEDULED_SUMMARIZE_RETRY_DAYS,
                ),
            ],
        )
        db.close.assert_called_once()

    def test_phase_summarize_continues_after_one_body_fails(self) -> None:
        db = mock.Mock()

        with (
            mock.patch("pipeline.scheduler.get_db", return_value=db),
            mock.patch("pipeline.scheduler.run_summarizer") as run_summarizer,
        ):
            run_summarizer.side_effect = [
                None,
                RuntimeError("slow model failure"),
                None,
                None,
            ]

            with self.assertLogs("pipeline.scheduler", level="ERROR") as logs:
                with self.assertRaisesRegex(
                    RuntimeError,
                    "Plainville School Committee",
                ):
                    scheduler._phase_summarize()

        self.assertEqual(len(run_summarizer.call_args_list), 4)
        self.assertIn(
            "Summarize failed for Plainville School Committee; continuing",
            "\n".join(logs.output),
        )
        db.close.assert_called_once()

    def test_phase_video_discovery_runs_kp_and_northtv_discovery(self) -> None:
        db = mock.Mock()

        with (
            mock.patch("pipeline.scheduler.get_db", return_value=db),
            mock.patch("pipeline.scheduler.discover_kp_meeting_videos") as kp_videos,
            mock.patch("pipeline.scheduler.discover_northtv_meeting_videos") as northtv_videos,
        ):
            scheduler._phase_video_discovery()

        kp_videos.assert_called_once_with(db)
        northtv_videos.assert_called_once_with(db)
        db.close.assert_called_once()

    def test_run_job_returns_failure_status_when_scrape_phase_fails(self) -> None:
        with (
            mock.patch("pipeline.scheduler._phase_scrape", side_effect=RuntimeError("boom")),
            mock.patch("pipeline.scheduler._phase_summarize") as summarize,
            mock.patch("pipeline.scheduler._phase_video_discovery") as videos,
            mock.patch(
                "pipeline.scheduler.EmailConfig.from_env",
                side_effect=ValueError("missing"),
            ),
        ):
            with self.assertLogs("pipeline.scheduler", level="ERROR") as logs:
                status = scheduler.run_job()

        self.assertFalse(status.ok)
        self.assertEqual(status.exit_code, 1)
        self.assertEqual(status.source_check_count, 0)
        self.assertIn("scrape", status.failed_phases)
        self.assertIn("Scrape phase failed", "\n".join(logs.output))
        summarize.assert_called_once()
        videos.assert_called_once()

    def test_run_job_returns_failure_status_when_source_check_evidence_is_incomplete(self) -> None:
        result = SourceCheckResult(
            run_id="run-1",
            source_key="boarddocs_plainville_plainville_school_committee",
            scraper_name="boarddocs_plainville",
            body_slug="Plainville School Committee",
        ).finish()

        with (
            mock.patch("pipeline.scheduler._phase_scrape", return_value=[result]),
            mock.patch("pipeline.scheduler._phase_summarize"),
            mock.patch("pipeline.scheduler._phase_video_discovery"),
            mock.patch(
                "pipeline.scheduler.EmailConfig.from_env",
                side_effect=ValueError("missing"),
            ),
        ):
            status = scheduler.run_job()

        self.assertFalse(status.ok)
        self.assertEqual(status.exit_code, 1)
        self.assertEqual(status.source_check_count, 1)
        self.assertIn("source_check_evidence", status.failed_phases)

    def test_run_job_returns_success_status_when_source_check_evidence_is_complete(self) -> None:
        results = [
            SourceCheckResult(
                run_id="run-1",
                source_key="boarddocs_plainville_plainville_school_committee",
                scraper_name="boarddocs_plainville",
                body_slug="Plainville School Committee",
            ).finish(),
            SourceCheckResult(
                run_id="run-1",
                source_key="civicplus_plainville_select_board",
                scraper_name="civicplus_plainville",
                body_slug="Select Board",
            ).finish(),
            SourceCheckResult(
                run_id="run-1",
                source_key="civicplus_plainville_planning_board",
                scraper_name="civicplus_plainville",
                body_slug="Planning Board",
            ).finish(),
            SourceCheckResult(
                run_id="run-1",
                source_key="kingphilip_scraper_king_philip_school_committee",
                scraper_name="kingphilip_scraper",
                body_slug="King Philip School Committee",
            ).finish(),
        ]

        with (
            mock.patch("pipeline.scheduler._phase_scrape", return_value=results),
            mock.patch("pipeline.scheduler._phase_summarize"),
            mock.patch("pipeline.scheduler._phase_video_discovery"),
            mock.patch(
                "pipeline.scheduler.EmailConfig.from_env",
                side_effect=ValueError("missing"),
            ),
        ):
            status = scheduler.run_job()

        self.assertTrue(status.ok)
        self.assertEqual(status.exit_code, 0)
        self.assertEqual(status.source_check_count, 4)
        self.assertEqual(status.failed_phases, ())

    def test_run_job_checks_digest_every_day(self) -> None:
        results = [
            SourceCheckResult(
                run_id="run-1",
                source_key="boarddocs_plainville_plainville_school_committee",
                scraper_name="boarddocs_plainville",
                body_slug="Plainville School Committee",
            ).finish(),
            SourceCheckResult(
                run_id="run-1",
                source_key="civicplus_plainville_select_board",
                scraper_name="civicplus_plainville",
                body_slug="Select Board",
            ).finish(),
            SourceCheckResult(
                run_id="run-1",
                source_key="civicplus_plainville_planning_board",
                scraper_name="civicplus_plainville",
                body_slug="Planning Board",
            ).finish(),
            SourceCheckResult(
                run_id="run-1",
                source_key="kingphilip_scraper_king_philip_school_committee",
                scraper_name="kingphilip_scraper",
                body_slug="King Philip School Committee",
            ).finish(),
        ]
        config = mock.Mock()

        with (
            mock.patch("pipeline.scheduler._phase_scrape", return_value=results),
            mock.patch("pipeline.scheduler._phase_summarize"),
            mock.patch("pipeline.scheduler._phase_video_discovery"),
            mock.patch("pipeline.scheduler.EmailConfig.from_env", return_value=config),
            mock.patch("pipeline.scheduler._phase_alert_and_digest") as alert_digest,
        ):
            status = scheduler.run_job()

        self.assertTrue(status.ok)
        alert_digest.assert_called_once_with(True, config)


if __name__ == "__main__":
    unittest.main()
