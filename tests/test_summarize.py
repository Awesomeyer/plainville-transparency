from __future__ import annotations

import contextlib
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from pipeline.db import DB, ensure_body, insert_document
from pipeline.summarize import (
    _download_document,
    _insert_summary,
    get_document_content,
    run_summarizer,
)


class SummarizeContentTests(unittest.TestCase):
    def _doc(self, **kwargs: object) -> dict:
        doc = {
            "content_text": None,
            "source_url": None,
            "document_format": "unknown",
        }
        doc.update(kwargs)
        return doc

    def test_get_document_content_returns_prescraped_text_without_network(self) -> None:
        session = MagicMock()

        content, media_type = get_document_content(
            self._doc(content_text="Pre-scraped BoardDocs agenda text."),
            session,
        )

        self.assertEqual(content, "Pre-scraped BoardDocs agenda text.")
        self.assertEqual(media_type, "text")
        session.get.assert_not_called()

    def test_get_document_content_returns_empty_when_no_url_or_text(self) -> None:
        session = MagicMock()

        content, media_type = get_document_content(self._doc(), session)

        self.assertIsNone(content)
        self.assertEqual(media_type, "")
        session.get.assert_not_called()

    def test_get_document_content_extracts_html_download(self) -> None:
        response = MagicMock()
        response.content = b"""
        <html>
          <head><style>.x { color: red; }</style></head>
          <body><nav>Menu</nav><p>Meeting notes here.</p></body>
        </html>
        """
        response.headers = {"content-type": "text/html; charset=utf-8"}
        response.raise_for_status = MagicMock()
        session = MagicMock()
        session.get.return_value = response

        content, media_type = get_document_content(
            self._doc(source_url="https://example.test/agenda.html", document_format="html"),
            session,
        )

        self.assertEqual(media_type, "text")
        self.assertIsInstance(content, str)
        self.assertIn("Meeting notes here.", content)
        self.assertNotIn("Menu", content)

    def test_get_document_content_returns_pdf_bytes_for_pdf_or_unknown(self) -> None:
        response = MagicMock()
        response.content = b"%PDF-1.7 test"
        response.headers = {"content-type": "application/pdf"}
        response.raise_for_status = MagicMock()
        session = MagicMock()
        session.get.return_value = response

        content, media_type = get_document_content(
            self._doc(source_url="https://example.test/packet.pdf", document_format="text_pdf"),
            session,
        )

        self.assertEqual(content, b"%PDF-1.7 test")
        self.assertEqual(media_type, "application/pdf")

    def test_get_document_content_handles_download_failure(self) -> None:
        session = MagicMock()
        session.get.side_effect = OSError("connection refused")

        with self.assertLogs("pipeline.summarize", level="WARNING"):
            content, media_type = get_document_content(
                self._doc(source_url="https://example.test/missing.pdf"),
                session,
            )

        self.assertIsNone(content)
        self.assertEqual(media_type, "")

    def test_download_document_retries_boarddocs_with_www_host(self) -> None:
        first = MagicMock()
        first.raise_for_status.side_effect = RuntimeError("forbidden")
        second = MagicMock()
        second.raise_for_status.return_value = None
        session = MagicMock()
        session.get.side_effect = [first, second]

        result = _download_document(
            "https://go.boarddocs.com/ma/plainville/Board.nsf/files/doc.docx",
            session,
        )

        self.assertIs(result, second)
        self.assertEqual(session.get.call_count, 2)
        self.assertEqual(
            session.get.call_args_list[1].args[0],
            "https://www.boarddocs.com/ma/plainville/Board.nsf/files/doc.docx",
        )


class SummaryInsertTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "summaries.db"
        self.db = DB(str(self.db_path))
        self.db.connect()
        ensure_body(self.db, "Select Board")

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def _insert_doc(self) -> tuple[int, dict]:
        doc_id = insert_document(
            self.db,
            {
                "body_slug": "Select Board",
                "meeting_date": "2026-05-18",
                "doc_type": "Agenda",
                "title": "Select Board Agenda",
                "source_url": "https://example.test/select-board-agenda.pdf",
                "document_format": "text_pdf",
            },
        )
        doc = self.db.fetchone("SELECT * FROM documents WHERE id = ?", (doc_id,))
        assert doc is not None
        return doc_id, doc

    def test_insert_summary_writes_summary_and_marks_document_summarized(self) -> None:
        doc_id, doc = self._insert_doc()
        result = {
            "summary_text": "The Select Board discussed the FY27 budget.",
            "model_used": "test-model",
            "input_tokens": 200,
            "output_tokens": 50,
        }

        summary_id = _insert_summary(self.db, doc_id, doc, result)

        summary = self.db.fetchone("SELECT * FROM summaries WHERE id = ?", (summary_id,))
        document = self.db.fetchone("SELECT summarized FROM documents WHERE id = ?", (doc_id,))
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(summary["document_id"], doc_id)
        self.assertEqual(summary["body_slug"], "Select Board")
        self.assertEqual(summary["meeting_date"], "2026-05-18")
        self.assertEqual(summary["summary_text"], result["summary_text"])
        self.assertEqual(summary["model_used"], "test-model")
        self.assertEqual(summary["input_tokens"], 200)
        self.assertEqual(summary["output_tokens"], 50)
        self.assertEqual(document, {"summarized": 1})

    def test_insert_summary_rejects_duplicate_document_summary(self) -> None:
        doc_id, doc = self._insert_doc()
        result = {
            "summary_text": "First summary.",
            "model_used": "test-model",
            "input_tokens": 10,
            "output_tokens": 5,
        }

        _insert_summary(self.db, doc_id, doc, result)

        with self.assertRaises(sqlite3.IntegrityError):
            _insert_summary(self.db, doc_id, doc, result)


class SummarizerDryRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "dry-run.db"
        self.db = DB(str(self.db_path))
        self.db.connect()
        ensure_body(self.db, "Planning Board")

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def test_dry_run_does_not_require_api_key_or_write(self) -> None:
        insert_document(
            self.db,
            {
                "body_slug": "Planning Board",
                "meeting_date": "2026-06-01",
                "doc_type": "Agenda",
                "title": "Planning Board Public Hearing",
                "source_url": "https://example.test/planning-agenda",
                "document_format": "html",
            },
        )

        output = io.StringIO()
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("pipeline.summarize.genai.Client") as client_cls,
            patch("pipeline.summarize.get_document_content") as content_fn,
            contextlib.redirect_stdout(output),
            self.assertLogs("pipeline.summarize", level="INFO") as logs,
        ):
            run_summarizer(self.db, dry_run=True, limit=5)

        client_cls.assert_not_called()
        content_fn.assert_not_called()
        self.assertIn("Found 1 unsummarized document(s)", "\n".join(logs.output))
        self.assertIn("1 would summarize, 0 skipped, 0 error(s)", output.getvalue())
        self.assertEqual(
            self.db.fetchone("SELECT COUNT(*) AS count FROM summaries"),
            {"count": 0},
        )
        self.assertEqual(
            self.db.fetchone("SELECT summarized FROM documents"),
            {"summarized": 0},
        )


if __name__ == "__main__":
    unittest.main()
