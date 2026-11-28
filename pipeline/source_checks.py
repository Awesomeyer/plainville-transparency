"""Helpers for recording read-side source check evidence."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from pipeline.db import DB, insert_source_check_run


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def make_run_id() -> str:
    return datetime.now().strftime("%Y%m%dT%H%M%S")


def check_mode(*, dry_run: bool = False, recent_only: bool = False) -> str:
    if dry_run:
        return "dry_run"
    if recent_only:
        return "recent"
    return "full"


def source_key(scraper_name: str, body_slug: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", f"{scraper_name}_{body_slug}".lower())
    return key.strip("_")


@dataclass
class SourceCheckResult:
    run_id: str
    source_key: str
    scraper_name: str
    body_slug: str
    check_mode: str = "recent"
    started_at: str = field(default_factory=now_text)
    finished_at: str | None = None
    status: str = "success"
    meetings_found: int = 0
    documents_found: int = 0
    documents_inserted: int = 0
    documents_skipped: int = 0
    errors: list[str] = field(default_factory=list)
    latest_document_date: str | None = None
    latest_source_url: str | None = None
    artifact_path: str | None = None
    association_issues: dict[str, list[str]] = field(default_factory=dict)
    coverage_gaps: dict[str, list[str]] = field(default_factory=dict)

    def finish(self, status: str | None = None) -> SourceCheckResult:
        self.finished_at = now_text()
        if status:
            self.status = status
        elif self.errors:
            saw_source_data = bool(
                self.meetings_found
                or self.documents_found
                or self.documents_inserted
                or self.documents_skipped
            )
            self.status = "partial" if saw_source_data else "failed"
        else:
            self.status = "success"
        return self

    def note_document(self, *, meeting_date: str | None, source_url: str | None) -> None:
        self.documents_found += 1
        if meeting_date and (
            self.latest_document_date is None or meeting_date > self.latest_document_date
        ):
            self.latest_document_date = meeting_date
            self.latest_source_url = source_url

    def to_row(self) -> dict:
        return {
            "run_id": self.run_id,
            "source_key": self.source_key,
            "scraper_name": self.scraper_name,
            "body_slug": self.body_slug,
            "check_mode": self.check_mode,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "meetings_found": self.meetings_found,
            "documents_found": self.documents_found,
            "documents_inserted": self.documents_inserted,
            "documents_skipped": self.documents_skipped,
            "errors_count": len(self.errors),
            "error_summary": "\n".join(self.errors[:10]) or None,
            "latest_document_date": self.latest_document_date,
            "latest_source_url": self.latest_source_url,
            "artifact_path": self.artifact_path,
        }


def record_source_check_result(db: DB, result: SourceCheckResult) -> int:
    return insert_source_check_run(db, result.to_row())
