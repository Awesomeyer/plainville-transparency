"""Resident-page navigation over disposable prepared data; no live services."""

import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from api.automatic_summary import PREVIEW_ROOT
from api.local_automatic_preview import create_app
from pipeline.db import get_db, insert_document
from tests.phase3_fixture import DailyFixture


class KPPagesTests(unittest.TestCase):
    def setUp(self):
        PREVIEW_ROOT.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=PREVIEW_ROOT)
        self.addCleanup(temp.cleanup)
        self.fixture = f = DailyFixture(Path(temp.name))
        f.document("2026-12-02")
        f.videos.append(f.video("2026-11-28"))
        f.run()
        with closing(get_db(str(f.output / "pilot.db"))) as db:
            self.pending_id = insert_document(
                db,
                dict(
                    body_slug="King Philip School Committee",
                    meeting_date="2026-12-01",
                    title="December 1 Agenda",
                    doc_type="Agenda",
                    source_url="https://www.kingphilip.org/pending.pdf",
                    document_format="text_pdf",
                ),
            )
            for body, title, day in [
                ("Select Board", "Other board agenda", "2026-12-03"),
                ("King Philip School Committee", "Sick Bank Agenda", "2026-12-04"),
                ("King Philip School Committee", "Policy Subcommittee Agenda", "2026-12-05"),
            ]:
                insert_document(
                    db,
                    dict(
                        body_slug=body,
                        meeting_date=day,
                        title=title,
                        doc_type="Agenda",
                        document_format="text_pdf",
                        source_url=f"https://www.kingphilip.org/{day}.pdf",
                    ),
                )
            self.pending_meeting = db.fetchone(
                "SELECT meeting_id FROM documents WHERE id=?", (self.pending_id,)
            )["meeting_id"]
        self.client = TestClient(create_app(f.output))
        clock = Mock(wraps=datetime)
        clock.now.return_value = datetime.fromisoformat("2026-11-29T12:00:00-05:00")
        patcher = patch("api.local_automatic_preview.datetime", clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_home_upcoming_then_recent_sorted_and_kp_only(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.text, "html.parser")
        self.assertEqual(
            [h.text for h in soup.select(".kp-section h2")],
            ["Upcoming meetings", "Recent coverage"],
        )
        cards = soup.select(".kp-meeting-card h3")
        self.assertEqual(
            [h.text.strip() for h in cards],
            ["December 1, 2026", "December 2, 2026", "November 28, 2026"],
        )
        self.assertIn("Summary pending", response.text)
        self.assertIn("Recording coverage", response.text)
        self.assertNotIn("Select Board", response.text)
        self.assertNotIn("December 4", response.text)
        for link in soup.select(".kp-meeting-card a"):
            page = self.client.get(link["href"])
            self.assertEqual(page.status_code, 200)
            self.assertIn('href="/"', page.text)

    def test_pending_page_has_official_sources_and_stable_correction_context(self):
        response = self.client.get(f"/meetings/{self.pending_meeting}")
        self.assertIn("Summary pending", response.text)
        self.assertIn("https://www.kingphilip.org/pending.pdf", response.text)
        correction = self.client.get(f"/corrections?meeting={self.pending_meeting}")
        self.assertEqual(correction.status_code, 200)
        self.assertIn("December 1, 2026", correction.text)
        self.assertIn(f"http://testserver/meetings/{self.pending_meeting}", correction.text)
        self.assertIn("email address will be added", correction.text)
        self.assertNotIn("mailto:", correction.text)
        self.assertNotIn("<form", correction.text)

    def test_all_navigation_works_and_generated_meeting_links_to_its_correction(self):
        soup = BeautifulSoup(self.client.get("/").text, "html.parser")
        for link in soup.select(".primary-nav a"):
            self.assertEqual(self.client.get(link["href"]).status_code, 200)
        recent = soup.select(".kp-section")[-1].select_one(".kp-meeting-card a")["href"]
        detail = BeautifulSoup(self.client.get(recent).text, "html.parser")
        correction = detail.select_one(".correction-card > a")["href"]
        self.assertEqual(correction, "/corrections?meeting=" + recent.split("/")[-1])
        self.assertEqual(self.client.get(correction).status_code, 200)
        self.assertEqual(self.client.get("/meetings/999999").status_code, 404)

    def test_no_writes_and_private_headers_and_search_escaping(self):
        files = list(self.fixture.output.glob("meeting-*.json")) + [
            self.fixture.output / "pilot.db"
        ]
        before = [p.read_bytes() for p in files]
        for url in ["/", "/search?q=2026", "/corrections", f"/meetings/{self.pending_meeting}"]:
            response = self.client.get(url)
            self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
            self.assertEqual(self.client.post(url).status_code, 405)
        self.assertEqual(before, [p.read_bytes() for p in files])
        self.assertNotIn("<script>", self.client.get("/search?q=<script>").text)
        self.assertIn("December 1, 2026", self.client.get("/search?q=2026-12-01").text)

    def test_empty_sections_are_honest_and_corrupt_metadata_is_unavailable(self):
        empty = self.fixture.source.parent / "empty"
        empty.mkdir()
        client = TestClient(create_app(empty))
        response = client.get("/")
        self.assertIn("No upcoming meetings", response.text)
        self.assertIn("summaries will appear", response.text)
        (empty / "pilot.db").write_bytes(b"not a database")
        self.assertEqual(client.get("/").status_code, 503)
