from __future__ import annotations

import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from api.config import settings
from api.db import ReadOnlyDB
from api.main import app
from api.rendering import render_safe_markdown, safe_source_url


class PublicMeetingRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "public-routes.db"
        conn = sqlite3.connect(self.db_path)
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
                meeting_date TEXT NOT NULL
            );
            CREATE TABLE documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                body_slug TEXT NOT NULL,
                meeting_id INTEGER,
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
                document_id INTEGER NOT NULL UNIQUE,
                body_slug TEXT NOT NULL,
                meeting_date TEXT,
                summary_text TEXT NOT NULL,
                model_used TEXT NOT NULL,
                input_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                digest_sent_at TEXT
            );
            INSERT INTO bodies (slug, display_name)
            VALUES ('Plainville School Committee', 'Plainville School Committee');
            INSERT INTO meetings (id, body_slug, meeting_date)
            VALUES (177, 'Plainville School Committee', '2026-09-03');
            INSERT INTO documents (
                id, body_slug, meeting_id, meeting_date, doc_type, title,
                source_url, document_format, content_text, summarized
            ) VALUES (
                177,
                'Plainville School Committee',
                177,
                '2026-09-03',
                'Agenda',
                'Regular Meeting followed by Executive Session',
                'https://go.boarddocs.com/ma/plainville/Board.nsf/Public?open&id=DWWSJX72FA0A',
                'html',
                'Official agenda fixture',
                1
            );
            INSERT INTO meetings (id, body_slug, meeting_date)
            VALUES (178, 'Plainville School Committee', '2026-08-13');
            INSERT INTO documents (
                id, body_slug, meeting_id, meeting_date, doc_type, title,
                source_url, document_format, content_text, summarized
            ) VALUES (
                178,
                'Plainville School Committee',
                178,
                '2026-08-13',
                'Minutes',
                'Minutes with unsafe summary fixture',
                'https://www.plainville.ma.us/minutes',
                'html',
                'Minutes fixture',
                1
            );
            INSERT INTO summaries (document_id, body_slug, meeting_date, summary_text, model_used)
            VALUES (
                178,
                'Plainville School Committee',
                '2026-08-13',
                '<script>alert("unsafe")</script> **Safe text** [bad](javascript:alert(1)) ' ||
                '![bad](javascript:alert(2)) [good](https://example.com/read) ' ||
                '![tracking](https://example.com/pixel.png)',
                'fixture'
            );
            INSERT INTO summaries (document_id, body_slug, meeting_date, summary_text, model_used)
            VALUES (
                177,
                'Plainville School Committee',
                '2026-09-03',
                'Legacy summary must not render after a source mismatch.',
                'fixture'
            );
            """
        )
        conn.commit()
        conn.close()
        self._original_db_path = settings.db_path
        settings.db_path = str(self.db_path)
        fixture_hash = hashlib.sha256(b"Official agenda fixture").hexdigest()
        self._fingerprint_patch = mock.patch(
            "api.public_records.EXPECTED_AGENDA_CONTENT_SHA256", fixture_hash
        )
        self._fingerprint_patch.start()
        self._demo_patch = mock.patch.multiple(
            settings, environment="local", local_public_record_demo=True
        )
        self._demo_patch.start()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self._demo_patch.stop()
        self._fingerprint_patch.stop()
        settings.db_path = self._original_db_path
        self._tmp.cleanup()

    def test_malformed_or_partial_schema_never_activates_prototype(self) -> None:
        for sql in (
            "CREATE TABLE schema_migrations (bogus TEXT)",
            "CREATE TABLE public_sources (id INTEGER)",
        ):
            with self.subTest(sql=sql):
                with sqlite3.connect(self.db_path) as conn:
                    conn.execute(sql)
                conn.close()
                response = self.client.get("/meetings/177")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.headers["X-Public-Record-Status"], "persistent-schema-invalid"
                )
                self.assertNotIn("Agenda-based preview", response.text)
                self.assertNotIn("Legacy summary must not render", response.text)

    def test_known_schema_names_are_case_insensitive_for_absence(self) -> None:
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("CREATE TABLE SCHEMA_MIGRATIONS (bogus TEXT)")
            conn.commit()
        finally:
            conn.close()
        response = self.client.get("/meetings/177")
        self.assertEqual(response.headers["X-Public-Record-Status"], "persistent-schema-invalid")

    def test_nonprototype_dates_anchors_and_escaped_claims(self) -> None:
        import json

        from bs4 import BeautifulSoup

        from api.public_record_contract import PublicRecordContract
        from api.public_record_view import source_anchor, view_record

        fixture = Path(__file__).resolve().parents[1] / "public_records/meeting-177-v1.json"
        payload = json.loads(fixture.read_text(encoding="utf-8"))
        payload["meeting"]["meeting_date"] = "2027-02-04"
        payload["headline"] = '<script>alert("headline")</script>'
        keys = ["a/b", "a-b", "a b", "a_b", "A-b", "é", "e\u0301", 'x"<svg/onload=alert(1)>']
        template_source = payload["provenance"]["sources"][0]
        payload["provenance"]["sources"] = []
        for key in keys:
            source = dict(template_source, source_key=key)
            payload["provenance"]["sources"].append(source)
        for citation in payload["citations"]:
            citation["source_key"] = keys[0]
            citation["supports"] = '<img src=x onerror="alert(1)">'
        payload["evidence_basis"]["source_keys"] = [keys[0]]
        payload["completeness"]["agenda"]["source_keys"] = keys
        record = PublicRecordContract.model_validate(payload)
        view = view_record(record, {})
        with mock.patch(
            "api.routes.public.load_persisted_public_record",
            return_value=(view, "persistent-ready"),
        ):
            response = self.client.get("/meetings/177")
        soup = BeautifulSoup(response.text, "html.parser")
        self.assertIn("February 4, 2027", soup.get_text())
        self.assertNotIn("September 3, 2026", soup.get_text())
        self.assertFalse(soup.select("script, img, svg"))
        anchors = [card["id"] for card in soup.select(".source-card")]
        self.assertEqual(len(set(anchors)), len(keys))
        for key in keys:
            self.assertIn(source_anchor(key), anchors)
            self.assertRegex(source_anchor(key), r"^official-source-[a-f0-9]+$")
        for link in soup.select('a[href^="#official-source-"]'):
            self.assertIn(link["href"][1:], anchors)

    def test_vertical_slice_is_agenda_based_cited_and_caveated(self) -> None:
        from bs4 import BeautifulSoup

        response = self.client.get("/meetings/177")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Public-Record-Status"], "ready")
        page = response.text
        self.assertIn("Agenda-based preview", page)
        self.assertIn("does not establish what occurred", page)
        self.assertIn("Agenda §11.A", page)
        self.assertIn("Agenda §8.A–D", page)
        self.assertIn("Source completeness", page)
        self.assertIn("Not separately identified", page)
        self.assertIn("Not found in current records", page)
        self.assertIn("AI-assisted public record", page)
        self.assertIn("/corrections?meeting=177", page)
        self.assertIn("Open official agenda", page)
        self.assertNotIn("Early Read", page)
        self.assertNotIn("digest-early-read", page)
        soup = BeautifulSoup(page, "html.parser")
        self.assertIsNotNone(soup.select_one("header.record-header .meeting-agenda-links a"))
        self.assertIsNotNone(soup.find("h2", string="Agenda notes"))
        self.assertIsNone(soup.find("h2", string="Meeting updates"))

    def test_agenda_packet_has_header_link_in_the_official_sources_view(self) -> None:
        from bs4 import BeautifulSoup

        agenda_url = "https://www.kingphilip.org/agenda-and-exhibits.pdf"
        minutes_url = "https://www.kingphilip.org/minutes.pdf"
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.executemany(
                """
                INSERT INTO documents (body_slug, meeting_id, doc_type, title, source_url)
                VALUES ('Plainville School Committee', 178, 'Meeting Packet', ?, ?)
                """,
                [
                    ("Agenda & Exhibits", agenda_url),
                    ("Approved Minutes", minutes_url),
                    ("Agenda & Exhibits", "javascript:alert(1)"),
                ],
            )

        response = self.client.get("/meetings/178")
        self.assertEqual(response.status_code, 200)
        page = BeautifulSoup(response.text, "html.parser")
        links = page.select("header .meeting-agenda-links a")
        self.assertEqual([link["href"] for link in links], [agenda_url])
        self.assertIsNotNone(page.find("a", href=minutes_url))

    def test_corrections_path_keeps_meeting_reference_and_stores_nothing(self) -> None:
        before = self.db_path.read_bytes()
        response = self.client.get("/corrections?meeting=177")
        after = self.db_path.read_bytes()

        self.assertEqual(response.status_code, 200)
        self.assertIn("Meeting 177", response.text)
        self.assertIn("does not collect or store submissions", response.text)
        self.assertEqual(before, after)

    def test_public_request_does_not_change_database_file(self) -> None:
        before = self.db_path.read_bytes()
        response = self.client.get("/meetings/177")
        after = self.db_path.read_bytes()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(before, after)

    def test_public_database_rejects_writes(self) -> None:
        db = ReadOnlyDB(str(self.db_path))
        db.connect()
        try:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("CREATE TABLE should_never_exist (id INTEGER)")
        finally:
            db.close()

    def test_existing_public_pages_render_with_local_stylesheet(self) -> None:
        routes = (
            "/",
            "/bodies/Plainville%20School%20Committee",
            "/search?q=unsafe",
            "/meetings/178",
            "/meetings/177",
            "/corrections?meeting=177",
        )

        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200)
                self.assertIn("/static/site.css", response.text)
                self.assertNotIn("cdn.tailwindcss.com", response.text)

    def test_legacy_summary_is_absent_from_public_rendering(self) -> None:
        response = self.client.get("/meetings/178")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('<script>alert("unsafe")</script>', response.text)
        self.assertNotIn("javascript:", response.text)
        self.assertNotIn("<img", response.text)
        self.assertNotIn("Safe text", response.text)
        self.assertNotIn('href="https://example.com/read"', response.text)
        self.assertIn("Minutes with unsafe summary fixture", response.text)

    def test_markdown_sanitizer_drops_unsafe_links_images_and_attributes(self) -> None:
        rendered = str(
            render_safe_markdown(
                '[unsafe](javascript:alert(1) "title") '
                "![unsafe](data:image/svg+xml;base64,PHN2Zz4=) "
                "![remote](https://example.com/pixel.png) "
                "[safe](https://example.com/path) "
                '<a href="https://example.com/raw" onclick="alert(3)" '
                'style="display:none">raw</a>'
            )
        )

        self.assertNotIn("javascript:", rendered)
        self.assertNotIn("data:", rendered)
        self.assertNotIn("<img", rendered)
        self.assertNotIn("onclick", rendered)
        self.assertNotIn("style=", rendered)
        self.assertIn('href="https://example.com/path"', rendered)
        self.assertIn('href="https://example.com/raw"', rendered)
        self.assertIn('rel="noopener noreferrer"', rendered)

    def test_source_url_policy_rejects_schemes_credentials_ports_and_unknown_hosts(self) -> None:
        self.assertIsNone(safe_source_url("javascript:alert(1)"))
        self.assertIsNone(safe_source_url("https://example.com/document"))
        self.assertIsNone(safe_source_url("https://user@www.plainville.ma.us/document"))
        self.assertIsNone(safe_source_url("https://www.plainville.ma.us:444/document"))
        self.assertIsNone(safe_source_url("https://evil.test\\@www.plainville.ma.us/document"))
        self.assertEqual(
            safe_source_url("https://www.plainville.ma.us/document"),
            "https://www.plainville.ma.us/document",
        )

    def test_source_identity_mismatch_falls_back_without_publishing_prototype(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute("UPDATE documents SET doc_type = 'Minutes' WHERE id = 177")
        conn.commit()
        conn.close()

        response = self.client.get("/meetings/177")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Public-Record-Status"], "source-identity-mismatch")
        self.assertNotIn("Agenda-based preview", response.text)
        self.assertNotIn("Legacy summary must not render", response.text)
        self.assertIn("Record temporarily unavailable", response.text)
        self.assertIn("Documents", response.text)

    def test_source_content_mismatch_suppresses_static_and_legacy_summaries(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute("UPDATE documents SET content_text = 'Changed agenda' WHERE id = 177")
        conn.commit()
        conn.close()

        response = self.client.get("/meetings/177")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Public-Record-Status"], "source-version-mismatch")
        self.assertNotIn("Agenda-based preview", response.text)
        self.assertNotIn("Legacy summary must not render", response.text)
        self.assertIn("Record temporarily unavailable", response.text)

    def test_unsafe_source_urls_never_render_for_new_legacy_or_search_pages(self) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute("UPDATE documents SET source_url = 'javascript:alert(1)' WHERE id = 177")
        conn.execute("UPDATE documents SET source_url = 'data:text/html,unsafe' WHERE id = 178")
        conn.commit()
        conn.close()

        new_record = self.client.get("/meetings/177")
        legacy_record = self.client.get("/meetings/178")
        search = self.client.get("/search?q=unsafe")

        self.assertEqual(new_record.headers["X-Public-Record-Status"], "unsafe-source-url")
        for response in (new_record, legacy_record, search):
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('href="javascript:', response.text)
            self.assertNotIn('href="data:', response.text)
        self.assertNotIn("Open official agenda", new_record.text)
        self.assertNotIn("Open ↗", legacy_record.text)
        self.assertNotIn("Source ↗", search.text)


if __name__ == "__main__":
    unittest.main()
