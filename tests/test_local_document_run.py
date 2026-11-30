from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from unittest.mock import Mock, patch

from api.automatic_summary import PREVIEW_ROOT, load_snapshot
from pipeline.boarddocs_scraper import BoardDocsScraper
from pipeline.civicplus_scraper import CivicPlusScraper
from pipeline.db import get_db, insert_document
from pipeline.local_document_run import download_pdf, run_document_pipeline
from pipeline.source_checks import SourceCheckResult
from pipeline.source_import import IMPORTABLE_BODIES
from pipeline.terra_runner import reserve_status, run_document_job_locked, single_writer
from tests.rehearse_phase1 import (
    BD,
    KP,
    PLANNING_URL,
    SELECT_URL,
    FixtureAccount,
    civicplus_listing,
    fixture_renderer,
    king_philip_listing,
    rehearse,
    write_pdf,
)


class DocumentPipelineTests(unittest.TestCase):
    def setUp(self):
        PREVIEW_ROOT.mkdir(parents=True, exist_ok=True)
        workspace = tempfile.TemporaryDirectory(dir=PREVIEW_ROOT)
        self.addCleanup(workspace.cleanup)
        self.output = Path(workspace.name) / "preview"
        self.source = Path(workspace.name) / "source.db"
        get_db(str(self.source)).close()
        today = date.today()
        self.instant = datetime(today.year, today.month, today.day, 16, tzinfo=UTC)

    @staticmethod
    def empty_import(*, db_path, bodies, **kwargs):
        return [SourceCheckResult("fixture", body, "fixture", body) for body in bodies]

    def seed(self, *, body=KP, title="Full School Committee Agenda & Exhibits", url=None):
        with closing(get_db(str(self.source))) as db:
            return insert_document(
                db,
                {
                    "body_slug": body,
                    "meeting_date": self.instant.date().isoformat(),
                    "doc_type": "Agenda",
                    "title": title,
                    "source_url": url or "https://www.kingphilip.org/fixture.pdf",
                    "document_format": "text_pdf",
                },
            )

    def test_rehearsal_preserves_page_and_recovers_without_duplicate_model_work(self):
        evidence = rehearse(self.output, self.source, renderer=fixture_renderer)
        reports = evidence["reports"]
        self.assertEqual(len(reports["initial"]["jobs"]), 2)
        self.assertEqual(reports["duplicate"]["jobs"], [])
        self.assertEqual(reports["duplicate"]["completed_skipped"], 2)
        self.assertEqual(reports["failed update"]["failures"][0]["attempts"], 1)
        self.assertEqual(reports["same-day retry"]["jobs"], [])
        self.assertEqual(reports["recovery"]["failures"], [])
        self.assertEqual(
            [job["images"] for job in evidence["fixture_generator_calls"]], [1, 0, 2, 2]
        )
        board = next(job for job in reports["initial"]["jobs"] if job["body"] == BD)
        page = Path(board["page"]).read_text(encoding="utf-8")
        self.assertIn("BoardDocs agenda, item 3", page)
        self.assertIn("Transportation exhibit.pdf", page)
        self.assertIn("saved-response replay", page)

    def test_discovery_uses_all_four_bodies_and_extensionless_pdf_inputs(self):
        day = self.instant.date()
        with (
            patch.object(
                BoardDocsScraper,
                "_get_meeting_list",
                return_value=[
                    {"numberdate": day.strftime("%Y%m%d"), "unique": "fixture", "name": "School"},
                ],
            ),
            patch.object(BoardDocsScraper, "_get_agenda_html", return_value="<h2>Agenda</h2>"),
            patch("pipeline.boarddocs_scraper.time.sleep"),
            patch("pipeline.kingphilip_scraper._fetch", return_value=king_philip_listing(day)),
            patch.object(CivicPlusScraper, "fetch_index_page", return_value=civicplus_listing(day)),
        ):
            observed = []

            def generate(meeting, sources, new_ids, gaps, output, run_dir):
                observed.extend((meeting["body"], source.url, source.media) for source in sources)
                return {"metrics": {"status": "published_locally"}}

            report = run_document_pipeline(
                self.source, self.output, now=self.instant, fetch=write_pdf, run_model=generate
            )
        self.assertEqual({body for body, _, _ in observed}, set(IMPORTABLE_BODIES))
        self.assertIn(("Select Board", SELECT_URL, "pdf"), observed)
        self.assertIn(("Planning Board", PLANNING_URL, "pdf"), observed)
        self.assertTrue(all(item["status"] == "success" for item in report["discovery"]))
        self.assertEqual(sum(body == BD and media == "text" for body, _, media in observed), 1)

    def test_source_open_is_readonly_wal_backup_and_overlap_blocks_discovery(self):
        with closing(sqlite3.connect(self.source)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("PRAGMA wal_autocheckpoint=0")
            writer.execute("INSERT INTO bodies (slug, display_name) VALUES ('fixture','fixture')")
            writer.commit()
            connect = sqlite3.connect
            opened_as_uri = []

            def track_open(path, *args, **kwargs):
                if str(path).startswith("file:"):
                    opened_as_uri.append((path, kwargs))
                return connect(path, *args, **kwargs)

            with patch("pipeline.local_document_run.sqlite3.connect", side_effect=track_open):
                run_document_pipeline(self.source, self.output, importer=self.empty_import)
            self.assertEqual(opened_as_uri, [(self.source.as_uri() + "?mode=ro", {"uri": True})])
            with closing(connect(self.output / "pilot.db")) as clone:
                self.assertEqual(
                    clone.execute("SELECT slug FROM bodies").fetchall(), [("fixture",)]
                )
            original = writer.execute("SELECT COUNT(*) FROM source_check_runs").fetchone()[0]
            self.assertEqual(original, 0)
        importer = Mock()
        with single_writer(self.output):
            with self.assertRaises(FileExistsError):
                run_document_pipeline(self.source, self.output, importer=importer)
        importer.assert_not_called()
        (self.output / "pilot.db").unlink()
        with self.assertRaisesRegex(ValueError, "database is missing"):
            run_document_pipeline(self.source, self.output, importer=importer)
        importer.assert_not_called()

    def test_exactly_one_next_day_retry_and_other_boards_continue(self):
        identity = self.seed()
        self.seed(body="Select Board", url=SELECT_URL)

        def importer(**kwargs):
            if list(kwargs["bodies"]) == [BD]:
                raise RuntimeError("fixture network error")
            return self.empty_import(**kwargs)

        def run_model(meeting, *args):
            status = "failed" if meeting["body"] == KP else "published_locally"
            return {"metrics": {"status": status, "stage": "generation", "reason": "fixture"}}

        def invoke(offset):
            return run_document_pipeline(
                self.source,
                self.output,
                importer=importer,
                fetch=write_pdf,
                run_model=run_model,
                now=self.instant + timedelta(days=offset),
            )

        initial = invoke(0)
        self.assertEqual([job["body"] for job in initial["jobs"]], [KP, "Select Board"])
        self.assertEqual(initial["discovery"][1]["status"], "failed")
        self.assertEqual(initial["failures"][0]["document_id"], identity)
        self.assertEqual(invoke(0)["failures"][0]["attempts"], 1)
        self.assertEqual(invoke(1)["failures"][0]["status"], "needs_attention")
        self.assertEqual([job["body"] for job in invoke(2)["jobs"]], ["Select Board"])

    def test_ambiguous_king_philip_existing_rows_are_held(self):
        self.seed()
        self.seed(
            title="Sick Bank Subcommittee Meeting 6:45 pm",
            url="https://www.kingphilip.org/sickbank.pdf",
        )
        run_model = Mock()
        report = run_document_pipeline(
            self.source,
            self.output,
            importer=self.empty_import,
            fetch=write_pdf,
            run_model=run_model,
            now=self.instant,
        )
        self.assertIn("subcommittee documents", report["association_issues"][0])
        self.assertIn("sickbank.pdf", report["association_issues"][0])
        run_model.assert_not_called()

    def test_standalone_king_philip_subcommittee_does_not_publish_as_full_committee(self):
        self.seed(title="Finance Subcommittee Meeting Agenda")
        run_model = Mock()
        report = run_document_pipeline(
            self.source,
            self.output,
            importer=self.empty_import,
            fetch=write_pdf,
            run_model=run_model,
            now=self.instant,
        )
        self.assertIn("outside School Committee scope", report["association_issues"][0])
        run_model.assert_not_called()

    def test_initial_older_document_discovery_cutoff_is_eastern(self):
        fixture_now = datetime(2026, 11, 25, 16, tzinfo=UTC)
        with closing(get_db(str(self.source))) as db:
            for url, fetched in (
                ("yesterday", "2026-11-25 02:00:00"),
                ("today", "2026-11-25 06:00:00"),
            ):
                identity = insert_document(
                    db,
                    {
                        "body_slug": KP,
                        "meeting_date": f"2026-10-{15 if url == 'today' else 14}",
                        "doc_type": "Agenda",
                        "source_url": f"https://www.kingphilip.org/{url}.pdf",
                        "document_format": "text_pdf",
                    },
                )
                db.execute("UPDATE documents SET fetched_at=? WHERE id=?", (fetched, identity))
                db.commit()
        run_model = Mock(return_value={"metrics": {"status": "deferred", "reason": "reserve"}})
        run_document_pipeline(
            self.source,
            self.output,
            importer=self.empty_import,
            fetch=write_pdf,
            run_model=run_model,
            now=fixture_now,
        )
        run_model.assert_called_once()
        self.assertEqual(run_model.call_args.args[0]["meeting_date"], "2026-10-15")

    def test_civicplus_notices_conflict_across_categories(self):
        day = self.instant.date()
        html = civicplus_listing(day).replace("Board of Health Agenda", "Select Board Agenda")
        html = html.replace(f"{day + timedelta(days=1):%B %d, %Y}", f"{day:%B %d, %Y}")
        marker = '<a href="' + SELECT_URL + '3"'
        row_start = html.rindex('<tr class="catAgendaRow">', 0, html.index(marker))
        row_end = html.index("</tr>", row_start) + len("</tr>")
        duplicate_session = html[row_start:row_end]
        html = (
            html[:row_start]
            + html[row_end:]
            + (
                f'<div id="cat3"><h2>Bi-County Collaborative</h2>'
                f'<a onclick="changeYear({day.year}, 3)">{day.year}</a>{duplicate_session}</div>'
            )
        )
        with (
            closing(get_db(str(self.source))) as db,
            patch.object(CivicPlusScraper, "fetch_index_page", return_value=html),
        ):
            scraper = CivicPlusScraper(db, body_filter="Select Board", recent_only=True, pilot=True)
            scraper.run()
            (result,) = scraper.source_check_results()
            self.assertIn(SELECT_URL + "3", result.association_issues[day.isoformat()][0])
            self.assertEqual(db.fetchall("SELECT id FROM documents"), [])

    def test_reserve_is_strict_and_requires_shared_bucket(self):
        observation = FixtureAccount("fixture").observe()
        self.assertIsNone(reserve_status(observation))
        windows = observation["buckets"]["codex"]
        windows["secondary"]["used_percent"] = 75
        self.assertIn("25%", reserve_status(observation))
        windows["secondary"]["used_percent"] = 74.9
        self.assertIsNone(reserve_status(observation))
        self.assertIn("missing", reserve_status({"buckets": {"codex_other": windows}}))
        del windows["secondary"]
        self.assertIn("missing", reserve_status(observation))

    def test_allowance_deferral_stops_remaining_jobs_without_counting_a_failure(self):
        self.seed()
        self.seed(body="Select Board", url=SELECT_URL)
        run_model = Mock(return_value={"metrics": {"status": "deferred", "reason": "reserve"}})
        report = run_document_pipeline(
            self.source,
            self.output,
            importer=self.empty_import,
            fetch=write_pdf,
            run_model=run_model,
            now=self.instant,
        )
        run_model.assert_called_once()
        self.assertEqual(len(report["deferred"]), 2)
        self.assertEqual(report["failures"], [])
        self.assertEqual(json.loads((self.output / "failures.json").read_text()), {})
        with self.assertRaises(FileNotFoundError):
            load_snapshot(self.output, 1)

    def test_bad_pdf_render_charges_only_the_source_that_failed(self):
        good = self.seed()
        bad = self.seed(title="Minutes", url="https://www.kingphilip.org/corrupt.pdf")

        def render(path, directory):
            if path.stem == f"document-{bad}":
                raise ValueError("Unreadable fixture PDF")
            return fixture_renderer(path, directory)

        def generate(run_dir, *_):
            (run_dir / "summary.md").write_text("## Fixture summary\n", encoding="utf-8")
            return 0

        run_model = partial(
            run_document_job_locked,
            executable="fixture",
            renderer=render,
            generator=generate,
            account_factory=FixtureAccount,
            generation_mode="saved-response-replay",
        )

        def invoke():
            return run_document_pipeline(
                self.source,
                self.output,
                importer=self.empty_import,
                fetch=write_pdf,
                run_model=run_model,
                now=self.instant,
            )

        first = invoke()
        self.assertEqual([item["document_id"] for item in first["failures"]], [bad])
        with self.assertRaises(FileNotFoundError):
            load_snapshot(self.output, 1)
        followup = invoke()
        self.assertEqual(followup["jobs"][0]["document_ids"], [good])
        self.assertEqual(load_snapshot(self.output, 1).completed_document_ids, [good])

    def test_download_rejects_official_host_redirect_to_other_host_before_fetch(self):
        response = Mock(is_redirect=True, headers={"Location": "https://example.com/other.pdf"})
        session = Mock()
        session.get.return_value.__enter__ = Mock(return_value=response)
        session.get.return_value.__exit__ = Mock(return_value=False)
        with patch("pipeline.local_document_run.requests.Session") as factory:
            factory.return_value.__enter__.return_value = session
            with self.assertRaisesRegex(ValueError, "outside approved"):
                download_pdf(SELECT_URL, self.output / "saved.pdf")
        session.get.assert_called_once()

    def test_download_sends_kp_identity_only_to_kp_host(self):
        response = Mock(is_redirect=False, status_code=200, headers={})
        response.iter_content.return_value = [b"%PDF-fixture"]
        session = Mock()
        session.get.return_value.__enter__ = Mock(return_value=response)
        session.get.return_value.__exit__ = Mock(return_value=False)
        self.output.mkdir()
        with patch("pipeline.local_document_run.requests.Session") as factory:
            factory.return_value.__enter__.return_value = session
            download_pdf("https://www.kingphilip.org/fixture.pdf", self.output / "kp.pdf")
            self.assertIn(
                "PlainvilleTransparencyBot/1.0",
                session.get.call_args.kwargs["headers"]["User-Agent"],
            )
            download_pdf(SELECT_URL, self.output / "town.pdf")
            self.assertEqual(session.get.call_args.kwargs["headers"], {})
