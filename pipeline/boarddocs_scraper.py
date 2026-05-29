"""
pipeline/boarddocs_scraper.py

Scraper for the Plainville School Committee meeting documents via BoardDocs.
Source: https://go.boarddocs.com/ma/plainville/Board.nsf/vpublic?open

BoardDocs exposes two POST endpoints:
  BD-GetMeetingsList   — returns a JSON array of all meetings
  PRINT-AgendaDetailed — returns HTML with agenda items and file attachments

Each meeting date is stored as exactly one document:
  - Minutes, if available for that date
  - Agenda, if no minutes exist yet

BoardDocs minutes for date X are posted as attachments on the *next* meeting's
agenda entry.  _parse_minutes_date() extracts the actual meeting date from the
attachment filename using four known date-format patterns.
"""

from __future__ import annotations

import argparse
import logging
import re
import time
from collections import defaultdict
from datetime import date, datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from pipeline.db import ensure_body, get_db, insert_document, url_already_fetched
from pipeline.source_checks import (
    SourceCheckResult,
    check_mode,
    make_run_id,
    record_source_check_result,
    source_key,
)

logger = logging.getLogger(__name__)

API_BASE_URL = "https://www.boarddocs.com/ma/plainville/Board.nsf"
PUBLIC_BASE_URL = "https://go.boarddocs.com/ma/plainville/Board.nsf"
COMMITTEE_ID = "A4EP6J588C05"
BODY_SLUG = "Plainville School Committee"
SCRAPER_NAME = "boarddocs_plainville"
CRAWL_DELAY = 10  # seconds — per robots.txt

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
}


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------


def _post(session: requests.Session, endpoint: str, data: dict) -> requests.Response:
    url = f"{API_BASE_URL}/{endpoint}"
    resp = session.post(url, data=data, headers=_HEADERS, timeout=30)
    resp.raise_for_status()
    return resp


def get_meeting_list(session: requests.Session) -> list[dict]:
    resp = _post(session, "BD-GetMeetingsList?open", {"current_committee_id": COMMITTEE_ID})
    return resp.json()


def get_agenda_html(session: requests.Session, meeting_unique: str) -> str:
    resp = _post(
        session,
        "PRINT-AgendaDetailed",
        {"id": meeting_unique, "current_committee_id": COMMITTEE_ID},
    )
    return resp.text


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _parse_numberdate(numberdate: str) -> date | None:
    try:
        return datetime.strptime(numberdate, "%Y%m%d").date()
    except ValueError:
        return None


def _classify_meeting_type(name: str) -> str:
    if "minutes" in name.lower():
        return "Minutes"
    return "Agenda"


def _agenda_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for div in soup.find_all("div", class_="print-file"):
        div.decompose()
    return soup.get_text(separator="\n", strip=True)


_MONTH_ABBR = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

_LONG_DATE_RE = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+(\d{1,2}),?\s+(20\d{2})\b",
    re.IGNORECASE,
)
_SHORT_DATE_RE = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+(\d{1,2})\s+(\d{2})\b",
    re.IGNORECASE,
)
_NUMERIC_DATE_RE = re.compile(r"\bfrom\s+(\d{1,2})\s+(\d{1,2})\s+(\d{2})\b")
_TRAILING_DATE_RE = re.compile(r"(\d{1,2})\s+(\d{1,2})\s+(\d{2})(?:\.\w+)?$")


def _parse_minutes_date(title: str) -> date | None:
    """Extract the meeting date a minutes attachment refers to from its filename."""
    m = _LONG_DATE_RE.search(title)
    if m:
        month = _MONTH_ABBR[m.group(1)[:3].lower()]
        return date(int(m.group(3)), month, int(m.group(2)))
    m = _SHORT_DATE_RE.search(title)
    if m:
        month = _MONTH_ABBR[m.group(1).lower()]
        return date(2000 + int(m.group(3)), month, int(m.group(2)))
    m = _NUMERIC_DATE_RE.search(title)
    if m:
        return date(2000 + int(m.group(3)), int(m.group(1)), int(m.group(2)))
    m = _TRAILING_DATE_RE.search(title)
    if m:
        return date(2000 + int(m.group(3)), int(m.group(1)), int(m.group(2)))
    return None


def _is_minutes_exhibit(title: str) -> bool:
    return "minutes" in title.lower()


def _infer_format(title: str) -> str:
    lower = title.lower()
    if lower.endswith(".docx") or lower.endswith(".doc"):
        return "docx"
    if lower.endswith(".pdf"):
        return "text_pdf"
    return "unknown"


# ---------------------------------------------------------------------------
# Main run
# ---------------------------------------------------------------------------


def run(
    db_path: str = "plainville.db",
    dry_run: bool = False,
    year_filter: int | None = None,
    recent_only: bool = False,
    run_id: str | None = None,
) -> SourceCheckResult:
    result = SourceCheckResult(
        run_id=run_id or make_run_id(),
        source_key=source_key(SCRAPER_NAME, BODY_SLUG),
        scraper_name=SCRAPER_NAME,
        body_slug=BODY_SLUG,
        check_mode=check_mode(dry_run=dry_run, recent_only=recent_only),
    )
    session = requests.Session()

    logger.info("Fetching meeting list for committee %s", COMMITTEE_ID)
    meetings = get_meeting_list(session)
    logger.info("Found %d total meetings", len(meetings))

    if year_filter:
        meetings = [
            m
            for m in meetings
            if _parse_numberdate(m.get("numberdate", "")) is not None
            and _parse_numberdate(m["numberdate"]).year == year_filter  # type: ignore[union-attr]
        ]
        logger.info("After year=%d filter: %d meetings", year_filter, len(meetings))

    # Group by date; prefer minutes over agenda for each date
    by_date: dict[date, dict] = defaultdict(dict)
    for m in meetings:
        meeting_date = _parse_numberdate(m.get("numberdate", ""))
        if not meeting_date:
            continue
        doc_type = _classify_meeting_type(m.get("name", ""))
        existing = by_date[meeting_date]
        if not existing or (doc_type == "Minutes" and existing.get("_doc_type") != "Minutes"):
            by_date[meeting_date] = {**m, "_doc_type": doc_type}

    selected = sorted(by_date.values(), key=lambda x: x.get("numberdate", ""))
    if recent_only:
        selected = selected[-1:]
        logger.info("recent_only=True — limiting to 1 most recent meeting")

    result.meetings_found = len(selected)
    for m in selected:
        meeting_date = _parse_numberdate(m.get("numberdate", ""))
        if meeting_date:
            result.note_document(
                meeting_date=meeting_date.isoformat(),
                source_url=f"{PUBLIC_BASE_URL}/PRINT-AgendaDetailed?id={m['unique']}",
            )

    if dry_run:
        for m in selected:
            d = _parse_numberdate(m.get("numberdate", ""))
            print(f"  {d}  {m['_doc_type']:<8}  {m.get('name', '')[:60]}")
        print(f"\n[dry-run] {len(selected)} meetings selected — nothing written.")
        return result.finish()

    db = get_db(db_path)
    ensure_body(db, BODY_SLUG)

    new_docs = 0
    skipped = 0
    errors = 0

    for m in selected:
        meeting_date = _parse_numberdate(m.get("numberdate", ""))
        if not meeting_date:
            continue

        meeting_name = m.get("name", "Untitled")
        meeting_unique = m["unique"]
        doc_type = m["_doc_type"]
        agenda_url = f"{PUBLIC_BASE_URL}/PRINT-AgendaDetailed?id={meeting_unique}"

        agenda_already_fetched = url_already_fetched(db, agenda_url)
        if agenda_already_fetched:
            result.documents_skipped += 1

        logger.info("  Fetching %s  %s", meeting_date, meeting_name[:60])
        try:
            html = get_agenda_html(session, meeting_unique)
            time.sleep(CRAWL_DELAY)
        except Exception as exc:
            errors += 1
            result.errors.append(f"agenda fetch error {meeting_unique}: {exc}")
            logger.error("  ! Failed to fetch agenda for %s: %s", meeting_unique, exc)
            continue

        # Stage minutes exhibits (posted as attachments on the following meeting)
        soup = BeautifulSoup(html, "html.parser")
        for div in soup.find_all("div", class_="print-file"):
            a = div.find("a", href=True)
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            if " (" in title:
                title = title[: title.rfind(" (")].strip()
            if not _is_minutes_exhibit(title):
                continue

            att_url = urljoin("https://go.boarddocs.com", a["href"].strip())
            if url_already_fetched(db, att_url):
                result.documents_skipped += 1
                continue

            minutes_date = _parse_minutes_date(title) or meeting_date
            result.note_document(meeting_date=minutes_date.isoformat(), source_url=att_url)
            try:
                doc_id = insert_document(
                    db,
                    {
                        "body_slug": BODY_SLUG,
                        "doc_type": "Minutes",
                        "meeting_date": minutes_date.isoformat(),
                        "title": title,
                        "source_url": att_url,
                        "document_format": _infer_format(title),
                    },
                )
                new_docs += 1
                result.documents_inserted += 1
                logger.info(
                    "    + Minutes doc_id=%d  %s (for %s)", doc_id, title[:50], minutes_date
                )
            except Exception as exc:
                errors += 1
                result.errors.append(f"minutes insert error {att_url}: {exc}")
                logger.error("    ! Error inserting minutes exhibit %s: %s", att_url, exc)

        # Insert the agenda/minutes entry itself
        if agenda_already_fetched:
            skipped += 1
            logger.debug("  Already fetched: %s", meeting_date)
        else:
            try:
                doc_id = insert_document(
                    db,
                    {
                        "body_slug": BODY_SLUG,
                        "doc_type": doc_type,
                        "meeting_date": meeting_date.isoformat(),
                        "title": meeting_name,
                        "source_url": agenda_url,
                        "document_format": "html",
                        "content_text": _agenda_text(html),
                    },
                )
                new_docs += 1
                result.documents_inserted += 1
                logger.info("    + %-7s doc_id=%d  %s", doc_type, doc_id, meeting_name[:50])
            except Exception as exc:
                errors += 1
                result.errors.append(f"agenda insert error {meeting_unique}: {exc}")
                logger.error("    ! Error inserting agenda %s: %s", meeting_unique, exc)

    result.finish()
    record_source_check_result(db, result)
    db.close()
    print(f"\nDone.  {new_docs} new documents, {skipped} already present, {errors} errors.")
    return result


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")

    parser = argparse.ArgumentParser(
        description="Scrape Plainville School Committee agendas and minutes from BoardDocs."
    )
    parser.add_argument("--year", type=int, metavar="YYYY", help="Only import this calendar year")
    parser.add_argument("--dry-run", action="store_true", help="Print without writing to DB")
    parser.add_argument("--db-path", default="plainville.db", help="SQLite database path")
    args = parser.parse_args()

    run(db_path=args.db_path, dry_run=args.dry_run, year_filter=args.year)
