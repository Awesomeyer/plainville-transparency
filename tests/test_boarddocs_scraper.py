from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline.boarddocs_scraper import _HEADERS, BoardDocsScraper, _default_config
from pipeline.config import (
    PLATFORM_REGISTRY,
    BoardDocsSourceConfig,
    PlatformScraper,
    get_platform_scraper,
)
from pipeline.db import DB, ensure_body, insert_document
from tests.test_config import PLAINVILLE_SCHOOL_BOARDDOCS


def _valid_config(**overrides: object) -> BoardDocsSourceConfig:
    data = {
        "name": "boarddocs_plainville",
        "state": "ma",
        "org": "plainville",
        "committee_id": "A4EP6J588C05",
        "body_slug": "Plainville School Committee",
        "crawl_delay_seconds": 0,
        "user_agent": _HEADERS["User-Agent"],
    }
    data.update(overrides)
    return BoardDocsSourceConfig(**data)


class BoardDocsConstructionTests(unittest.TestCase):
    def test_accepts_valid_config(self) -> None:
        cfg = _valid_config()
        scraper = BoardDocsScraper(cfg)

        self.assertIs(scraper.config, cfg)
        self.assertEqual(scraper._api_base, "https://www.boarddocs.com/ma/plainville/Board.nsf")
        self.assertEqual(scraper._public_base, "https://go.boarddocs.com/ma/plainville/Board.nsf")

    def test_requires_state(self) -> None:
        with self.assertRaises(ValueError):
            BoardDocsScraper(_valid_config(state=""))

    def test_requires_org(self) -> None:
        with self.assertRaises(ValueError):
            BoardDocsScraper(_valid_config(org=""))

    def test_requires_committee_id(self) -> None:
        with self.assertRaises(ValueError):
            BoardDocsScraper(_valid_config(committee_id=""))

    def test_requires_body_slug(self) -> None:
        with self.assertRaises(ValueError):
            BoardDocsScraper(_valid_config(body_slug=""))

    def test_custom_user_agent(self) -> None:
        scraper = BoardDocsScraper(_valid_config(user_agent="CustomBot/1.0"))

        self.assertEqual(scraper._headers, {"User-Agent": "CustomBot/1.0"})
        self.assertEqual(scraper._session.headers["User-Agent"], "CustomBot/1.0")

    def test_default_user_agent_fallback(self) -> None:
        scraper = BoardDocsScraper(_valid_config(user_agent=""))

        self.assertEqual(scraper._headers, {"User-Agent": _HEADERS["User-Agent"]})
        self.assertEqual(scraper._session.headers["User-Agent"], _HEADERS["User-Agent"])


class BoardDocsRegistryTests(unittest.TestCase):
    def test_protocol_conformance(self) -> None:
        self.assertIsInstance(BoardDocsScraper(_valid_config()), PlatformScraper)

    def test_registry_contains_boarddocs_scraper(self) -> None:
        self.assertIs(PLATFORM_REGISTRY["boarddocs"], BoardDocsScraper)

    def test_get_platform_scraper_returns_boarddocs_instance(self) -> None:
        cfg = _valid_config()
        instance = get_platform_scraper(cfg)

        self.assertIsInstance(instance, BoardDocsScraper)
        self.assertIs(instance.config, cfg)


class BoardDocsBehaviorParityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "boarddocs.db"
        self.db = DB(str(self.db_path))
        self.db.connect()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def test_default_config_matches_plainville_fixture(self) -> None:
        self.assertEqual(_default_config(), PLAINVILLE_SCHOOL_BOARDDOCS)

    def test_dry_run_returns_source_check_result_without_recording_row(self) -> None:
        scraper = BoardDocsScraper(_valid_config())
        meetings = [
            {"numberdate": "20260507", "name": "Regular Meeting", "unique": "meeting-1"},
            {"numberdate": "20260514", "name": "Regular Meeting", "unique": "meeting-2"},
        ]

        with (
            mock.patch.object(scraper, "_get_meeting_list", return_value=meetings),
            mock.patch.object(scraper, "_get_agenda_html", return_value="<html></html>"),
        ):
            results = scraper.scrape(
                db=self.db,
                run_id="run-1",
                recent_only=True,
                dry_run=True,
            )

        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertEqual(result.run_id, "run-1")
        self.assertEqual(result.source_key, "boarddocs_plainville_plainville_school_committee")
        self.assertEqual(result.scraper_name, "boarddocs_plainville")
        self.assertEqual(result.body_slug, "Plainville School Committee")
        self.assertEqual(result.check_mode, "dry_run")
        self.assertEqual(result.status, "success")
        self.assertEqual(result.meetings_found, 1)
        self.assertEqual(result.documents_found, 1)
        self.assertEqual(result.latest_document_date, "2026-05-14")
        row = self.db.fetchone("SELECT COUNT(*) AS count FROM source_check_runs")
        self.assertEqual(row, {"count": 0})

    def test_non_dry_run_records_source_check_row(self) -> None:
        scraper = BoardDocsScraper(_valid_config())
        meetings = [{"numberdate": "20260507", "name": "Regular Meeting", "unique": "meeting-1"}]

        with (
            mock.patch.object(scraper, "_get_meeting_list", return_value=meetings),
            mock.patch.object(
                scraper,
                "_get_agenda_html",
                return_value="<html><body>Agenda</body></html>",
            ),
            mock.patch("pipeline.boarddocs_scraper.time.sleep", return_value=None),
        ):
            results = scraper.scrape(db=self.db, run_id="run-2", recent_only=True)

        self.assertEqual(len(results), 1)
        row = self.db.fetchone(
            """
            SELECT run_id, source_key, scraper_name, body_slug, check_mode, status,
                   meetings_found, documents_found, documents_inserted
            FROM source_check_runs
            """
        )

        self.assertEqual(
            row,
            {
                "run_id": "run-2",
                "source_key": "boarddocs_plainville_plainville_school_committee",
                "scraper_name": "boarddocs_plainville",
                "body_slug": "Plainville School Committee",
                "check_mode": "recent",
                "status": "success",
                "meetings_found": 1,
                "documents_found": 1,
                "documents_inserted": 1,
            },
        )

    def test_legacy_print_url_counts_as_existing_agenda(self) -> None:
        cfg = _valid_config()
        scraper = BoardDocsScraper(cfg)
        meetings = [{"numberdate": "20260507", "name": "Regular Meeting", "unique": "meeting-1"}]
        ensure_body(self.db, cfg.body_slug)
        insert_document(
            self.db,
            {
                "body_slug": cfg.body_slug,
                "doc_type": "Agenda",
                "meeting_date": "2026-05-07",
                "title": "Regular Meeting",
                "source_url": (
                    "https://go.boarddocs.com/ma/plainville/Board.nsf/"
                    "PRINT-AgendaDetailed?id=meeting-1"
                ),
                "document_format": "html",
            },
        )

        with (
            mock.patch.object(scraper, "_get_meeting_list", return_value=meetings),
            mock.patch.object(
                scraper,
                "_get_agenda_html",
                return_value="<html><body>Agenda</body></html>",
            ),
            mock.patch("pipeline.boarddocs_scraper.time.sleep", return_value=None),
        ):
            results = scraper.scrape(db=self.db, run_id="run-3", recent_only=True)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].documents_inserted, 0)
        self.assertEqual(results[0].documents_skipped, 1)
        document_count = self.db.fetchone("SELECT COUNT(*) AS count FROM documents")
        self.assertEqual(document_count, {"count": 1})


if __name__ == "__main__":
    unittest.main()
