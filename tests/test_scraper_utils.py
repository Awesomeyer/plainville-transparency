from __future__ import annotations

import unittest
from datetime import date
from unittest import mock

from pipeline import boarddocs_scraper, civicplus_scraper, kingphilip_scraper


class CivicPlusParserTests(unittest.TestCase):
    def test_parse_civicplus_date_accepts_known_formats(self) -> None:
        cases = {
            "Jun 26, 2019": date(2019, 6, 26),
            "January 8, 2024": date(2024, 1, 8),
            "01/08/2024": date(2024, 1, 8),
            "2024-01-08": date(2024, 1, 8),
            "  Jun 26, 2019  ": date(2019, 6, 26),
        }

        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(civicplus_scraper.parse_civicplus_date(value), expected)

    def test_parse_civicplus_date_returns_none_for_invalid_values(self) -> None:
        self.assertIsNone(civicplus_scraper.parse_civicplus_date("garbage"))
        self.assertIsNone(civicplus_scraper.parse_civicplus_date(""))

    def test_normalize_body_name_collapses_whitespace_and_applies_overrides(self) -> None:
        self.assertEqual(civicplus_scraper.normalize_body_name("  Select  Board  "), "Select Board")
        self.assertEqual(
            civicplus_scraper.normalize_body_name("Community Preservation"),
            "Community Preservation Committee",
        )

    def test_build_absolute_url_preserves_absolute_and_expands_relative_urls(self) -> None:
        self.assertEqual(
            civicplus_scraper.build_absolute_url("/AgendaCenter/ViewFile/Agenda/_123"),
            "https://www.plainville.ma.us/AgendaCenter/ViewFile/Agenda/_123",
        )
        self.assertEqual(
            civicplus_scraper.build_absolute_url("https://example.test/doc.pdf"),
            "https://example.test/doc.pdf",
        )
        self.assertEqual(
            civicplus_scraper.build_absolute_url("http://example.test/doc.pdf"),
            "http://example.test/doc.pdf",
        )

    def test_detect_format_from_url_extension(self) -> None:
        cases = {
            "https://example.test/agenda.pdf": "text_pdf",
            "https://example.test/minutes.docx": "docx",
            "https://example.test/page.html": "html",
            "https://example.test/page.htm": "html",
            "https://example.test/file": "unknown",
            "https://example.test/agenda.pdf?v=2": "text_pdf",
        }

        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(civicplus_scraper.detect_format(url), expected)

    def test_resolve_body_from_shared_notice_title(self) -> None:
        self.assertEqual(
            civicplus_scraper.resolve_body_from_title("Canceled - Select Board Meeting"),
            "Select Board",
        )
        self.assertEqual(
            civicplus_scraper.resolve_body_from_title("Planning Board Public Hearing"),
            "Planning Board",
        )
        self.assertIsNone(civicplus_scraper.resolve_body_from_title("Unmapped Notice"))


class BoardDocsParserTests(unittest.TestCase):
    def test_post_uses_www_api_host_and_browser_user_agent(self) -> None:
        response = mock.Mock()
        response.raise_for_status.return_value = None
        session = mock.Mock()
        session.post.return_value = response

        result = boarddocs_scraper._post(session, "BD-GetMeetingsList?open", {"x": "y"})

        self.assertIs(result, response)
        session.post.assert_called_once()
        url = session.post.call_args.args[0]
        headers = session.post.call_args.kwargs["headers"]
        self.assertTrue(url.startswith("https://www.boarddocs.com/ma/plainville/Board.nsf/"))
        self.assertIn("Mozilla/5.0", headers["User-Agent"])
        self.assertNotIn("X-Requested-With", headers)

    def test_parse_numberdate(self) -> None:
        self.assertEqual(boarddocs_scraper._parse_numberdate("20260507"), date(2026, 5, 7))
        self.assertIsNone(boarddocs_scraper._parse_numberdate("not-a-date"))

    def test_agenda_public_url_uses_browser_openable_boarddocs_route(self) -> None:
        self.assertEqual(
            boarddocs_scraper._agenda_public_url(
                boarddocs_scraper.PUBLIC_BASE_URL,
                "DTLKVL53B079",
            ),
            "https://go.boarddocs.com/ma/plainville/Board.nsf/Public?open&id=DTLKVL53B079",
        )

    def test_legacy_agenda_print_url_preserved_for_duplicate_detection(self) -> None:
        self.assertEqual(
            boarddocs_scraper._legacy_agenda_print_url(
                boarddocs_scraper.PUBLIC_BASE_URL,
                "DTLKVL53B079",
            ),
            "https://go.boarddocs.com/ma/plainville/Board.nsf/PRINT-AgendaDetailed?id=DTLKVL53B079",
        )

    def test_classify_meeting_type(self) -> None:
        self.assertEqual(boarddocs_scraper._classify_meeting_type("Approved Minutes"), "Minutes")
        self.assertEqual(boarddocs_scraper._classify_meeting_type("Regular Meeting"), "Agenda")

    def test_parse_minutes_date_from_known_filename_patterns(self) -> None:
        cases = {
            "Minutes January 8 2024.pdf": date(2024, 1, 8),
            "Approved Minutes Jan 8 24.pdf": date(2024, 1, 8),
            "Minutes from 1 8 24.pdf": date(2024, 1, 8),
            "Plainville School Committee 1 8 24.pdf": date(2024, 1, 8),
        }

        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(boarddocs_scraper._parse_minutes_date(title), expected)

    def test_minutes_exhibit_and_format_helpers(self) -> None:
        self.assertTrue(boarddocs_scraper._is_minutes_exhibit("Approved Minutes.pdf"))
        self.assertFalse(boarddocs_scraper._is_minutes_exhibit("Budget Exhibit.pdf"))
        self.assertEqual(boarddocs_scraper._infer_format("Minutes.pdf"), "text_pdf")
        self.assertEqual(boarddocs_scraper._infer_format("Minutes.docx"), "docx")
        self.assertEqual(boarddocs_scraper._infer_format("Minutes"), "unknown")

    def test_agenda_text_removes_attachment_blocks(self) -> None:
        html = """
        <html><body>
          <h1>Regular Meeting</h1>
          <div class="print-file"><a href="/file.pdf">Attachment</a></div>
          <p>Discuss FY27 budget.</p>
        </body></html>
        """

        text = boarddocs_scraper._agenda_text(html)

        self.assertIn("Regular Meeting", text)
        self.assertIn("Discuss FY27 budget.", text)
        self.assertNotIn("Attachment", text)


class KingPhilipParserTests(unittest.TestCase):
    def test_parse_date_from_title_and_filename(self) -> None:
        self.assertEqual(
            kingphilip_scraper._parse_date("April 27, 2026 Agenda & Exhibits"),
            date(2026, 4, 27),
        )
        self.assertEqual(
            kingphilip_scraper._parse_date("April-27-2026-School-Committee-Agenda.pdf"),
            date(2026, 4, 27),
        )
        self.assertIsNone(kingphilip_scraper._parse_date("No date here"))

    def test_is_meeting_doc_matches_agendas_and_minutes(self) -> None:
        self.assertTrue(kingphilip_scraper._is_meeting_doc("School Committee Agenda"))
        self.assertTrue(kingphilip_scraper._is_meeting_doc("Approved Minutes"))
        self.assertFalse(kingphilip_scraper._is_meeting_doc("Budget Presentation"))

    def test_malformed_year_does_not_create_2202_meeting(self):
        self.assertIsNone(kingphilip_scraper._parse_date("September-23-22024-Agenda.pdf"))
        links = kingphilip_scraper.parse_document_links(
            '<a href="/September-23-22024-Agenda.pdf">September 23, 2024 Agenda</a>', pilot=True
        )
        self.assertEqual(links[0]["meeting_date"], date(2024, 9, 23))
        self.assertNotIn("conflicting_date", links[0])

    def test_pilot_excludes_sick_bank_before_date_conflict(self):
        html = '<a href="/Sick-Bank-Meeting-Unit-A-October-15-2026.pdf">October 19, 2026 Agenda</a>'
        self.assertEqual(kingphilip_scraper.parse_document_links(html, pilot=True), [])
        self.assertEqual(len(kingphilip_scraper.parse_document_links(html)), 1)

    def test_parse_document_links_filters_and_normalizes_kp_pdfs(self) -> None:
        html = """
        <html><body>
          <a href="/files/April-27-2026-School-Committee-Agenda.pdf">
            April 27, 2026 School Committee Agenda 7:00 PM
          </a>
          <a href="/files/April-27-2026-School-Committee-Agenda.pdf">Duplicate</a>
          <a href="https://drive.google.com/file/d/example">April 27, 2026 Agenda</a>
          <a href="/files/Budget-Presentation.pdf">Budget Presentation</a>
          <a href="/files/April-1-2026-Approved-Minutes.pdf">
            April 1, 2026 Approved Minutes
          </a>
        </body></html>
        """

        links = kingphilip_scraper.parse_document_links(html)

        self.assertEqual(len(links), 2)
        self.assertEqual(
            links[0]["url"],
            "https://www.kingphilip.org/files/April-27-2026-School-Committee-Agenda.pdf",
        )
        self.assertEqual(links[0]["doc_type"], "Meeting Packet")
        self.assertEqual(links[0]["meeting_date"], date(2026, 4, 27))
        self.assertEqual(links[1]["meeting_date"], date(2026, 4, 1))


if __name__ == "__main__":
    unittest.main()
