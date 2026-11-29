"""
pipeline/kingphilip_scraper.py

Scraper for the King Philip Regional School Committee meeting documents.
Source: https://www.kingphilip.org/about/school-committee/

The listing page is a single WordPress page with accordion panels per school
year. Each document link's text contains the meeting date and document type
(e.g. "April 6, 2026 Agenda & Exhibits" or "March 23, 2026 Approved Minutes").

King Philip posts combined packets (agenda + prior draft minutes + exhibits)
as a single PDF rather than separate agenda and minutes files, so all matched
links are stored as doc_type "Meeting Packet".

KP Policy Subcommittee posts with only ~2-day notice; this scraper runs daily
to support the alert system in digest.py.
"""

from __future__ import annotations

import argparse
import logging
import re
import time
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

BASE_URL = "https://www.kingphilip.org"
LISTING_URL = f"{BASE_URL}/about/school-committee/"
BODY_SLUG = "King Philip School Committee"
SCRAPER_NAME = "kingphilip_scraper"

# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

_DATE_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+(\d{1,2}),?\s+(\d{4})(?!\d)",
    re.IGNORECASE,
)

_FILENAME_DATE_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|"
    r"September|October|November|December)-(\d{1,2})-(\d{4})(?!\d)",
    re.IGNORECASE,
)


def _parse_date(text: str) -> date | None:
    for pattern in (_DATE_RE, _FILENAME_DATE_RE):
        m = pattern.search(text)
        if m:
            try:
                return datetime.strptime(
                    f"{m.group(1).capitalize()} {m.group(2)} {m.group(3)}",
                    "%B %d %Y",
                ).date()
            except ValueError:
                pass
    return None


def _is_meeting_doc(text: str) -> bool:
    t = text.lower()
    return "minutes" in t or "agenda" in t


# ---------------------------------------------------------------------------
# Page scraping
# ---------------------------------------------------------------------------


def _fetch(url: str, session: requests.Session) -> str:
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    return resp.text


def parse_document_links(html: str, *, pilot: bool = False) -> list[dict]:
    """
    Parse all agenda/minutes PDF links from the School Committee page.

    Returns a list of dicts with keys: url, title, doc_type, meeting_date.
    """
    soup = BeautifulSoup(html, "html.parser")
    results: list[dict] = []
    seen_urls: set[str] = set()

    for a in soup.find_all("a", href=True):
        href: str = a["href"].strip()
        if not href:
            continue
        if "drive.google.com" in href:
            continue

        url = urljoin(BASE_URL, href)
        if "kingphilip.org" not in url:
            continue
        if not url.lower().endswith(".pdf"):
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)

        title = a.get_text(" ", strip=True)
        if pilot and re.search(
            r"\bsub[\s-]*committee\b|\bsick[\s-]*bank\b", f"{title} {url}", re.I
        ):
            continue
        title_date, url_date = _parse_date(title), _parse_date(url)
        meeting_date = title_date or url_date
        if not meeting_date:
            logger.debug("  No date — skipping: %s | %s", title[:60], url)
            continue

        if not (_is_meeting_doc(title) or _is_meeting_doc(url)):
            logger.debug("  No doc type — skipping: %s | %s", title[:60], url)
            continue

        results.append(
            {
                "url": url,
                "title": title,
                "doc_type": "Meeting Packet",
                "meeting_date": meeting_date,
                **(
                    {"conflicting_date": url_date}
                    if pilot and title_date and url_date and title_date != url_date
                    else {}
                ),
            }
        )

    return results


# ---------------------------------------------------------------------------
# Main run
# ---------------------------------------------------------------------------


def run(
    db_path: str = "plainville.db",
    dry_run: bool = False,
    year_filter: int | None = None,
    recent_only: bool = False,
    run_id: str | None = None,
    pilot: bool = False,
) -> SourceCheckResult:
    result = SourceCheckResult(
        run_id=run_id or make_run_id(),
        source_key=source_key(SCRAPER_NAME, BODY_SLUG),
        scraper_name=SCRAPER_NAME,
        body_slug=BODY_SLUG,
        check_mode=check_mode(dry_run=dry_run, recent_only=recent_only),
    )
    session = requests.Session()
    session.headers["User-Agent"] = (
        "PlainvilleTransparencyBot/1.0 (civic transparency project; contact: see site)"
    )

    logger.info("Fetching %s", LISTING_URL)
    html = _fetch(LISTING_URL, session)
    time.sleep(0.5)

    links = parse_document_links(html, pilot=pilot) if pilot else parse_document_links(html)
    logger.info("Found %d agenda/minutes PDF links total", len(links))

    if year_filter:
        links = [lnk for lnk in links if lnk["meeting_date"].year == year_filter]
        logger.info("  After year=%d filter: %d links", year_filter, len(links))

    if pilot:
        for link in links:
            if "conflicting_date" in link:
                for day in (link["meeting_date"], link["conflicting_date"]):
                    result.association_issues.setdefault(day.isoformat(), []).append(
                        f"Title and filename identify different dates: {link['url']}"
                    )
        links = [
            link
            for link in links
            if link["meeting_date"].isoformat() not in result.association_issues
        ]
    elif recent_only and links:
        most_recent = max(lnk["meeting_date"] for lnk in links)
        links = [lnk for lnk in links if lnk["meeting_date"] == most_recent]
        logger.info("recent_only=True — limiting to most recent meeting (%s)", most_recent)

    result.meetings_found = len({lnk["meeting_date"] for lnk in links})
    for lnk in links:
        result.note_document(
            meeting_date=lnk["meeting_date"].isoformat(),
            source_url=lnk["url"],
        )

    if dry_run:
        for lnk in sorted(links, key=lambda x: x["meeting_date"]):
            print(f"  {lnk['meeting_date']}  {lnk['doc_type']:<15}  {lnk['title'][:60]}")
        print(f"\n[dry-run] {len(links)} documents found — nothing written.")
        return result.finish()

    db = get_db(db_path)
    ensure_body(db, BODY_SLUG)

    new_docs = 0
    skipped = 0
    errors = 0

    for lnk in links:
        if url_already_fetched(db, lnk["url"]):
            skipped += 1
            result.documents_skipped += 1
            continue

        try:
            doc_id = insert_document(
                db,
                {
                    "body_slug": BODY_SLUG,
                    "doc_type": lnk["doc_type"],
                    "meeting_date": lnk["meeting_date"].isoformat(),
                    "title": lnk["title"],
                    "source_url": lnk["url"],
                    "document_format": "text_pdf",
                },
            )
            new_docs += 1
            result.documents_inserted += 1
            logger.info(
                "  + %s  %-15s  doc_id=%d  %s",
                lnk["meeting_date"],
                lnk["doc_type"],
                doc_id,
                lnk["title"][:50],
            )
        except Exception as exc:
            errors += 1
            result.errors.append(f"insert error {lnk['url']}: {exc}")
            logger.error("  ! Error inserting %s: %s", lnk["url"], exc)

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
        description="Scrape King Philip School Committee agendas and minutes."
    )
    parser.add_argument("--year", type=int, metavar="YYYY", help="Only import this calendar year")
    parser.add_argument("--dry-run", action="store_true", help="Print without writing to DB")
    parser.add_argument("--db-path", default="plainville.db", help="SQLite database path")
    args = parser.parse_args()

    run(db_path=args.db_path, dry_run=args.dry_run, year_filter=args.year)
