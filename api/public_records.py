"""Fixture-like public records for the first source-backed vertical slice.

The public record is deliberately separate from private summaries. A record is returned
only when the expected official source row is present in SQLite. Public requests do not
generate, update, or persist this content.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from api.db import ReadOnlyDB
from api.public_record_contract import load_public_record_contract
from api.public_record_view import view_record
from api.rendering import safe_source_url

_MEETING_ID = 177
_DOCUMENT_ID = 177
_EXPECTED_BODY = "Plainville School Committee"
_EXPECTED_DATE = "2026-09-03"
_EXPECTED_SOURCE_URL = (
    "https://go.boarddocs.com/ma/plainville/Board.nsf/Public?open&id=DWWSJX72FA0A"
)
EXPECTED_AGENDA_CONTENT_SHA256 = "44817d63be62150094ec48f7b08f1ee73f1a7951191f87c9de4b02453163e188"


@dataclass(frozen=True)
class PublicRecordLookup:
    record: dict | None
    status: str


_CONTRACT = load_public_record_contract(
    str(Path(__file__).resolve().parents[1] / "public_records" / "meeting-177-v1.json")
)


def load_public_record(db: ReadOnlyDB, meeting_id: int) -> PublicRecordLookup:
    """Return the approved record only when source identity and content match."""
    if meeting_id != _MEETING_ID:
        return PublicRecordLookup(None, "not-configured")
    source = db.fetchone(
        """
        SELECT d.id, d.meeting_id, d.body_slug, d.meeting_date, d.doc_type,
               d.title, d.source_url, d.document_format, d.content_text
        FROM documents d
        WHERE d.id = ? AND d.meeting_id = ?
        """,
        (_DOCUMENT_ID, _MEETING_ID),
    )
    if source is None:
        return PublicRecordLookup(None, "source-missing")
    if safe_source_url(source["source_url"]) is None:
        return PublicRecordLookup(None, "unsafe-source-url")
    if (
        source["body_slug"] != _EXPECTED_BODY
        or source["meeting_date"] != _EXPECTED_DATE
        or source["doc_type"].lower() != "agenda"
        or source["source_url"] != _EXPECTED_SOURCE_URL
    ):
        return PublicRecordLookup(None, "source-identity-mismatch")
    source_content = str(source.get("content_text") or "").encode("utf-8")
    if hashlib.sha256(source_content).hexdigest() != EXPECTED_AGENDA_CONTENT_SHA256:
        return PublicRecordLookup(None, "source-version-mismatch")
    record = view_record(_CONTRACT, {})
    record["record_kind"] = "Agenda-based preview"
    record["basis"] = (
        "This record is based on the posted agenda. It describes what was scheduled and does "
        "not establish what occurred at the meeting."
    )
    return PublicRecordLookup(record, "ready")
