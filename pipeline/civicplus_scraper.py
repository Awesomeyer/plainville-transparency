"""
pipeline/civicplus_scraper.py — CivicPlus Agenda Center scraper.

Scrapes meeting agendas and minutes from Plainville, MA's CivicPlus instance,
covering ~20 municipal bodies, and inserts them into the documents table.

Usage examples:
    # Dry run — discover what would be fetched for Select Board in 2024
    python pipeline/civicplus_scraper.py --dry-run --body "Select Board" --year 2024

    # Fetch Select Board 2024 into SQLite
    python pipeline/civicplus_scraper.py --body "Select Board" --year 2024

    # Full run — all bodies, all years
    python pipeline/civicplus_scraper.py
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError as _e:
    sys.exit(f"Missing dependency: {_e}\nInstall with: pip install requests beautifulsoup4")

from pipeline.db import DB, ensure_body, get_db, insert_document, url_already_fetched
from pipeline.source_checks import (
    SourceCheckResult,
    check_mode,
    make_run_id,
    record_source_check_result,
    source_key,
)

# ── Constants ─────────────────────────────────────────────────────────────────

BASE_URL = "https://www.plainville.ma.us/AgendaCenter"
UPDATE_ENDPOINT = "https://www.plainville.ma.us/AgendaCenter/UpdateCategoryList"
SCRAPER_NAME = "civicplus_plainville"
DEFAULT_RATE_LIMIT_S = 1.5
MAX_RETRIES = 3
CIVICPLUS_PRIORITY_BODIES = ("Select Board", "Planning Board")

# Known mismatches between CivicPlus category names and body slugs in the DB.
BODY_NAME_OVERRIDES: dict[str, str] = {
    "Community Preservation": "Community Preservation Committee",
    "Charter Review": "Charter Review Committee",
    "Open Space": "Open Space & Recreation Committee",
    "Taxation Aid": "Taxation Aid Committee",
}

# Some CivicPlus categories are shared public-notice boards that publish
# agendas for multiple Plainville bodies.  The scraper infers the true body
# from the document title rather than the category name.
_SHARED_NOTICE_CATEGORIES: frozenset[str] = frozenset(
    {
        "Bi-County Collaborative",
        "Select Board",
    }
)

# Title-prefix → body_slug mapping used when resolving shared notice-board docs.
_TITLE_BODY_PATTERNS: list[tuple[str, str]] = [
    ("Bi-County Collaborative", "Bi-County Collaborative"),
    ("Bi-County", "Bi-County Collaborative"),
    ("Bi Country", "Bi-County Collaborative"),
    ("Bi- County", "Bi-County Collaborative"),
    ("Select Board", "Select Board"),
    ("Board of Assessors", "Board of Assessors"),
    ("Board of Health", "Board of Health"),
    ("Board of Library Trustees", "Board of Library Trustees"),
    ("Board of Registrars", "Board of Registrars"),
    ("Charter Review Committee", "Charter Review Committee"),
    ("Community Preservation", "Community Preservation Committee"),
    ("Conservation Commission", "Conservation Commission"),
    ("Council on Aging", "Council on Aging"),
    ("Finance Committee", "Finance Committee"),
    ("Plainville Historical", "Historical Commission"),
    ("Historical Commission", "Historical Commission"),
    ("Plainville Housing", "Housing Authority"),
    ("Keep Plainville Beautiful", "Keep Plainville Beautiful"),
    ("Local MA Cultural", "Local Massachusetts Cultural Council"),
    ("Master Plan Committee", "Master Plan Committee"),
    ("Metacomet", "Metacomet Emergency Communications Center Board"),
    ("MECC Board", "Metacomet Emergency Communications Center Board"),
    ("Open Space", "Open Space & Recreation Committee"),
    ("Park Commissioners", "Park Commissioners"),
    ("Permanent Building", "Permanent Building & Maintenance Committee"),
    ("Planning Board", "Planning Board"),
    ("Plainville School Committee", "School Committee"),
    ("Redevelopment Authority", "Redevelopment Authority"),
    ("Taxation Aid", "Taxation Aid Committee"),
    ("Town Clerk", "Town Clerk & Board of Registrars"),
    ("Zoning Board of Appeals", "Zoning Board of Appeals"),
    ("Annual Town", "Elections & Town Meetings"),
    ("Emergency Management", "Emergency Management Committee"),
    ("B. H. Wood School Council", "B.H. Wood School Council"),
    ("B.H. Wood School Council", "B.H. Wood School Council"),
    ("Anna Ware Jackson", "Anna Ware Jackson School Council"),
    ("Committee to Appoint", "Committee to Appoint a Tri-County School Committee Member"),
    ("School Regionalization", "School Regionalization Committee"),
    (
        "Bristol County Public Health Emergency Preparedness Executive",
        "Bristol County Public Health Emergency Preparedness Executive Committee",
    ),
    (
        "Bristol County Public Health Emergency Preparedness Coalition",
        "Bristol County Public Health Preparedness Coalition",
    ),
    (
        "Bristol Norfolk Public Health Partners",
        "Bristol County Public Health Preparedness Coalition",
    ),
    (
        "Eastern Regional Commission",
        "Eastern Regional Commission on the Status of Women & Girls",
    ),
    ("GATRA", "Greater Attleboro Taunton Regional Transit Authority"),
    ("Greater Attleboro", "Greater Attleboro Taunton HOME Consortium"),
    ("KP Regional", "KP Regional Town Administrators/Managers"),
    ("Massachusetts Gaming", "Massachusetts Gaming Commission"),
    ("Metro South", "Metro South / West Workforce Development Board"),
    ("Norfolk County Advisory Board", "Norfolk County Advisory Board"),
    ("Norfolk County Commissioners", "Norfolk County Commissioners"),
    ("Norfolk County Mosquito", "Norfolk County Mosquito Control District Commission"),
    ("Norfolk County Retirement", "Norfolk County Retirement Board"),
    ("North Attleborough", "North Attleborough Plainville Health Group"),
    ("SRPEDD", "SRPEDD Southeastern Regional Planning Economic Development District"),
]

_CANCELED_RE = re.compile(
    r"^(Canceled due to [^:\-]+ ?[:\-]\s*|CANCELED[-\s]+|Canceled\s*[-:]\s*|"
    r"Postponed:\s*|Meeting Canceled[-\s]*)",
    re.IGNORECASE,
)


def resolve_body_from_title(title: str | None) -> str | None:
    if not title:
        return None
    stripped = _CANCELED_RE.sub("", title).strip()
    for prefix, slug in _TITLE_BODY_PATTERNS:
        if stripped.startswith(prefix) or title.startswith(prefix):
            return slug
    return None


# ── Data classes ──────────────────────────────────────────────────────────────


@dataclass
class CategoryInfo:
    cat_id: int
    name: str
    years: list[int]


@dataclass
class MeetingRecord:
    category_name: str
    meeting_date: date
    agenda_url: str | None
    agenda_title: str | None
    minutes_url: str | None
    minutes_title: str | None


@dataclass
class ScraperStats:
    categories_found: int = 0
    meetings_found: int = 0
    documents_inserted: int = 0
    documents_skipped_dedup: int = 0
    errors: list[str] = field(default_factory=list)
    body_stats: dict[str, BodyScrapeStats] = field(default_factory=dict)


@dataclass
class BodyScrapeStats:
    meetings_found: int = 0
    documents_found: int = 0
    documents_inserted: int = 0
    documents_skipped: int = 0
    errors: list[str] = field(default_factory=list)
    latest_document_date: str | None = None
    latest_source_url: str | None = None


# ── Utility functions ─────────────────────────────────────────────────────────


def parse_civicplus_date(date_str: str) -> date | None:
    date_str = date_str.strip()
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, fmt).date()
        except ValueError:
            continue
    return None


def normalize_body_name(raw_name: str) -> str:
    name = " ".join(raw_name.split())
    return BODY_NAME_OVERRIDES.get(name, name)


def build_absolute_url(relative: str) -> str:
    base = "https://www.plainville.ma.us"
    if relative.startswith("http"):
        return relative
    return urljoin(base, relative)


def detect_format(url: str) -> str:
    lower = url.lower().split("?")[0]
    if lower.endswith(".docx"):
        return "docx"
    if lower.endswith(".pdf"):
        return "text_pdf"
    if lower.endswith(".html") or lower.endswith(".htm"):
        return "html"
    return "unknown"


def setup_logging(log_level: str = "INFO") -> logging.Logger:
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    level = getattr(logging, log_level.upper(), logging.INFO)
    fmt = "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s"
    handlers: list[logging.Handler] = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(log_dir / "civicplus_scraper.log", encoding="utf-8"),
    ]
    logging.basicConfig(level=level, format=fmt, handlers=handlers)
    return logging.getLogger(__name__)


# ── Main scraper class ────────────────────────────────────────────────────────


class CivicPlusScraper:
    def __init__(
        self,
        db: DB,
        rate_limit_s: float = DEFAULT_RATE_LIMIT_S,
        dry_run: bool = False,
        body_filter: str | None = None,
        year_filter: int | None = None,
        recent_only: bool = False,
        pilot: bool = False,
    ) -> None:
        self.db = db
        self.rate_limit_s = rate_limit_s
        self.dry_run = dry_run
        self.body_filter_label = body_filter
        self.body_filter = body_filter.lower() if body_filter else None
        self.year_filter = year_filter
        self.recent_only = recent_only
        self.pilot = pilot
        self.association_issues: dict[str, list[str]] = {}
        self.stats = ScraperStats()
        self._csrf_token: str | None = None
        self._last_request_time: float = 0.0
        self._session = requests.Session()
        self._session.headers.update(
            {"User-Agent": ("PlainvilleTransparencyBot/1.0 (public-interest civic data project)")}
        )
        self._logger = logging.getLogger(__name__)

    # ── HTTP helpers ──────────────────────────────────────────────────────────

    def _body_stats(self, body_slug: str) -> BodyScrapeStats:
        return self.stats.body_stats.setdefault(body_slug, BodyScrapeStats())

    def _body_for_meeting(self, meeting: MeetingRecord) -> str:
        if meeting.category_name in _SHARED_NOTICE_CATEGORIES:
            if self.pilot:
                return (
                    resolve_body_from_title(meeting.agenda_title)
                    or resolve_body_from_title(meeting.minutes_title)
                    or meeting.category_name
                )
            return resolve_body_from_title(meeting.agenda_title) or meeting.category_name
        return meeting.category_name

    def _matches_body_filter(self, body_slug: str) -> bool:
        return self.body_filter is None or self.body_filter in body_slug.lower()

    def _note_document_seen(
        self,
        body_slug: str,
        *,
        meeting_date: date,
        source_url: str,
    ) -> BodyScrapeStats:
        body_stats = self._body_stats(body_slug)
        body_stats.documents_found += 1
        meeting_date_text = meeting_date.isoformat()
        if (
            body_stats.latest_document_date is None
            or meeting_date_text > body_stats.latest_document_date
        ):
            body_stats.latest_document_date = meeting_date_text
            body_stats.latest_source_url = source_url
        return body_stats

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_time
        wait = self.rate_limit_s - elapsed
        if wait > 0:
            time.sleep(wait)
        self._last_request_time = time.monotonic()

    def _request(
        self,
        method: str,
        url: str,
        retry: int = 0,
        **kwargs: object,
    ) -> requests.Response:
        self._throttle()
        try:
            resp = self._session.request(method, url, timeout=30, **kwargs)  # type: ignore[arg-type]
        except requests.RequestException as exc:
            if retry < MAX_RETRIES:
                wait = 2**retry
                self._logger.warning(
                    "Connection error for %s (%s); retrying in %ds", url, exc, wait
                )
                time.sleep(wait)
                return self._request(method, url, retry=retry + 1, **kwargs)
            raise

        if resp.status_code in (429, 503):
            if retry < MAX_RETRIES:
                wait = 2**retry
                self._logger.warning("HTTP %d for %s; backing off %ds", resp.status_code, url, wait)
                time.sleep(wait)
                return self._request(method, url, retry=retry + 1, **kwargs)
            resp.raise_for_status()

        return resp

    def _get(self, url: str, **kwargs: object) -> requests.Response:
        return self._request("GET", url, **kwargs)

    def _post(self, url: str, data: dict, **kwargs: object) -> requests.Response:
        return self._request("POST", url, data=data, **kwargs)

    # ── Phase 1: Index page ───────────────────────────────────────────────────

    def fetch_index_page(self) -> str:
        self._logger.info("Fetching AgendaCenter index: %s", BASE_URL)
        resp = self._get(BASE_URL)
        resp.raise_for_status()
        self._extract_csrf(resp)
        return resp.text

    def _extract_csrf(self, resp: requests.Response) -> None:
        soup = BeautifulSoup(resp.text, "html.parser")
        tag = soup.find("input", {"name": "__RequestVerificationToken"})
        if tag and tag.get("value"):
            self._csrf_token = str(tag["value"])
            return
        token = resp.cookies.get("__RequestVerificationToken") or self._session.cookies.get(
            "__RequestVerificationToken"
        )
        if token:
            self._csrf_token = token

    # ── Phase 2: Category discovery ───────────────────────────────────────────

    def parse_categories(self, html: str) -> list[CategoryInfo]:
        soup = BeautifulSoup(html, "html.parser")
        categories: dict[int, CategoryInfo] = {}

        for section in soup.find_all("div", id=re.compile(r"^cat\d+$")):
            cat_id_match = re.search(r"^cat(\d+)$", section.get("id", ""))
            if not cat_id_match:
                continue
            cat_id = int(cat_id_match.group(1))

            h2 = section.find("h2")
            raw_name = h2.get_text(strip=True) if h2 else f"Category {cat_id}"
            name = normalize_body_name(raw_name)

            years: list[int] = []
            for link in section.find_all("a"):
                for attr in ("href", "onclick"):
                    val = link.get(attr, "")
                    m = re.search(r"changeYear\((\d{4}),\s*(\d+)", val)
                    if m:
                        year_val = int(m.group(1))
                        link_cat_id = int(m.group(2))
                        if link_cat_id == cat_id and year_val not in years:
                            years.append(year_val)

            years.sort(reverse=True)
            categories[cat_id] = CategoryInfo(cat_id=cat_id, name=name, years=years)

        result = list(categories.values())
        self._logger.info("Discovered %d categories", len(result))
        self.stats.categories_found = len(result)
        return result

    def extract_category_html(self, html: str, cat_id: int) -> str:
        soup = BeautifulSoup(html, "html.parser")
        section = soup.find("div", id=f"cat{cat_id}")
        if not section:
            return html
        return str(section)

    # ── Phase 3: Year iteration ───────────────────────────────────────────────

    def fetch_year_html(self, cat_id: int, year: int) -> str:
        data: dict[str, object] = {"catID": cat_id, "year": year}
        headers: dict[str, str] = {}
        if self._csrf_token:
            data["__RequestVerificationToken"] = self._csrf_token
            headers["X-XSRF-TOKEN"] = self._csrf_token
            headers["RequestVerificationToken"] = self._csrf_token

        resp = self._post(UPDATE_ENDPOINT, data=data, headers=headers)

        if resp.status_code in (400, 403) and self._csrf_token:
            self._logger.debug(
                "CSRF-protected response (%d) for cat %d/%d; retrying without token",
                resp.status_code,
                cat_id,
                year,
            )
            resp = self._post(UPDATE_ENDPOINT, data={"catID": cat_id, "year": year})

        resp.raise_for_status()
        return resp.text

    # ── Phase 4: Meeting parsing ──────────────────────────────────────────────

    def parse_meetings(self, html: str, category_name: str) -> list[MeetingRecord]:
        soup = BeautifulSoup(html, "html.parser")
        meetings: list[MeetingRecord] = []

        for row in soup.find_all("tr", class_="catAgendaRow"):
            cells = row.find_all("td", recursive=False)
            if not cells:
                continue

            meeting_date: date | None = None
            h3 = cells[0].find("h3")
            if h3:
                strong = h3.find("strong")
                aria = strong.get("aria-label", "") if strong else ""
                date_str = re.sub(r"^(Agenda|Minutes)\s+for\s+", "", aria, flags=re.I)
                meeting_date = parse_civicplus_date(date_str)
                if not meeting_date:
                    meeting_date = parse_civicplus_date(h3.get_text(" ", strip=True))

            if not meeting_date:
                continue

            agenda_url: str | None = None
            agenda_title: str | None = None
            agenda_link = cells[0].find("p", recursive=False) or cells[0]
            link = agenda_link.find("a", href=re.compile(r"/AgendaCenter/ViewFile/", re.I))
            if link:
                agenda_url = build_absolute_url(str(link["href"]))
                agenda_title = link.get_text(strip=True) or "Agenda"

            minutes_url: str | None = None
            minutes_title: str | None = None
            if len(cells) > 1:
                min_cell = next(
                    (c for c in cells[1:] if "minutes" in " ".join(c.get("class") or [])),
                    cells[1],
                )
                link = min_cell.find("a", href=re.compile(r"/AgendaCenter/ViewFile/", re.I))
                if link:
                    minutes_url = build_absolute_url(str(link["href"]))
                    minutes_title = link.get_text(strip=True) or "Minutes"

            if agenda_url or minutes_url:
                meetings.append(
                    MeetingRecord(
                        category_name=category_name,
                        meeting_date=meeting_date,
                        agenda_url=agenda_url,
                        agenda_title=agenda_title,
                        minutes_url=minutes_url,
                        minutes_title=minutes_title,
                    )
                )

        return meetings

    # ── Phase 5: Insertion ────────────────────────────────────────────────────

    def _insert_record(
        self,
        meeting: MeetingRecord,
        doc_type: str,
        doc_url: str,
        doc_title: str | None,
    ) -> None:
        body_slug = self._body_for_meeting(meeting)
        if not self._matches_body_filter(body_slug):
            self._logger.debug(
                "SKIP (resolved body %r does not match filter %r)",
                body_slug,
                self.body_filter_label,
            )
            return

        body_stats = self._note_document_seen(
            body_slug,
            meeting_date=meeting.meeting_date,
            source_url=doc_url,
        )

        if url_already_fetched(self.db, doc_url):
            if self.pilot:
                existing = self.db.fetchone(
                    "SELECT body_slug, meeting_date FROM documents WHERE source_url = ?", (doc_url,)
                )
                if existing != {
                    "body_slug": body_slug,
                    "meeting_date": meeting.meeting_date.isoformat(),
                }:
                    self.association_issues.setdefault(meeting.meeting_date.isoformat(), []).append(
                        f"URL already has a conflicting meeting association: {doc_url}"
                    )
            self._logger.debug("SKIP (already fetched): %s", doc_url)
            self.stats.documents_skipped_dedup += 1
            body_stats.documents_skipped += 1
            return

        if self.dry_run:
            self._logger.info(
                "[DRY RUN] Would insert %s %s %s -> %s",
                body_slug,
                doc_type,
                meeting.meeting_date.isoformat(),
                doc_url,
            )
            self.stats.documents_inserted += 1
            body_stats.documents_inserted += 1
            return

        ensure_body(self.db, body_slug)
        try:
            doc_id = insert_document(
                self.db,
                {
                    "body_slug": body_slug,
                    "doc_type": doc_type,
                    "meeting_date": meeting.meeting_date.isoformat(),
                    "title": doc_title,
                    "source_url": doc_url,
                    "document_format": detect_format(doc_url),
                },
            )
            self.stats.documents_inserted += 1
            body_stats.documents_inserted += 1
            self._logger.info(
                "Inserted [%d] %s %s %s",
                doc_id,
                body_slug,
                doc_type,
                meeting.meeting_date.isoformat(),
            )
        except Exception as exc:
            self._logger.error("Failed to insert %s: %s", doc_url, exc)
            self.stats.errors.append(f"insert error {doc_url}: {exc}")
            body_stats.errors.append(f"insert error {doc_url}: {exc}")

    # ── Orchestration ─────────────────────────────────────────────────────────

    def run(self) -> ScraperStats:
        try:
            index_html = self.fetch_index_page()
        except Exception as exc:
            self._logger.error("Failed to fetch AgendaCenter index: %s", exc)
            self.stats.errors.append(f"index fetch: {exc}")
            return self.stats

        categories = self.parse_categories(index_html)

        if self.body_filter:
            categories = [
                c
                for c in categories
                if self.body_filter in c.name.lower()
                or (self.pilot and c.name in _SHARED_NOTICE_CATEGORIES)
            ]
            self._logger.info("Body filter %r -> %d categories", self.body_filter, len(categories))

        current_year = date.today().year
        pilot_meetings: list[MeetingRecord] = []

        for cat in categories:
            if self.recent_only:
                years_to_scrape = [current_year]
            elif self.year_filter:
                years_to_scrape = [self.year_filter]
            else:
                years_to_scrape = cat.years
            if not years_to_scrape:
                years_to_scrape = [current_year]

            self._logger.info(
                "Category: %r (id=%d) — %d year(s)", cat.name, cat.cat_id, len(years_to_scrape)
            )

            for year in years_to_scrape:
                try:
                    first_year = cat.years[0] if cat.years else current_year
                    if year == current_year and year == first_year:
                        year_html = self.extract_category_html(index_html, cat.cat_id)
                    else:
                        year_html = self.fetch_year_html(cat.cat_id, year)
                except Exception as exc:
                    self._logger.error("Failed to fetch %s/%d: %s", cat.name, year, exc)
                    self.stats.errors.append(f"{cat.name}/{year}: {exc}")
                    report_body = self.body_filter_label if self.pilot else cat.name
                    self._body_stats(report_body or cat.name).errors.append(
                        f"{cat.name}/{year}: {exc}"
                    )
                    continue

                meetings = self.parse_meetings(year_html, cat.name)
                self._logger.debug("  %s %d -> %d meetings", cat.name, year, len(meetings))

                if self.pilot:
                    pilot_meetings.extend(
                        m for m in meetings if self._matches_body_filter(self._body_for_meeting(m))
                    )
                    break
                elif self.recent_only and meetings:
                    most_recent = max(m.meeting_date for m in meetings)
                    meetings = [m for m in meetings if m.meeting_date == most_recent]
                    self._logger.info(
                        "  recent_only=True — %s limited to %s", cat.name, most_recent
                    )

                for meeting in meetings:
                    body_slug = self._body_for_meeting(meeting)
                    if self._matches_body_filter(body_slug):
                        self.stats.meetings_found += 1
                        self._body_stats(body_slug).meetings_found += 1

                for meeting in meetings:
                    if meeting.agenda_url:
                        self._insert_record(
                            meeting, "Agenda", meeting.agenda_url, meeting.agenda_title
                        )
                    if meeting.minutes_url:
                        self._insert_record(
                            meeting, "Minutes", meeting.minutes_url, meeting.minutes_title
                        )
                if self.recent_only:
                    break  # only need current year for each category

        if self.pilot:
            self._import_pilot_meetings(pilot_meetings)
        return self.stats

    def _import_pilot_meetings(self, meetings: list[MeetingRecord]) -> None:
        grouped: dict[date, list[MeetingRecord]] = defaultdict(list)
        for meeting in meetings:
            grouped[meeting.meeting_date].append(meeting)
        for day, records in grouped.items():
            agendas = {m.agenda_url: m for m in records if m.agenda_url}
            minutes = {m.minutes_url: m for m in records if m.minutes_url}
            if len(agendas) > 1 or len(minutes) > 1:
                self.association_issues[day.isoformat()] = [
                    "Multiple same-day notices require association review: "
                    + ", ".join(sorted(agendas.keys() | minutes.keys()))
                ]
                continue
            self.stats.meetings_found += 1
            self._body_stats(self._body_for_meeting(records[0])).meetings_found += 1
            for url, record in agendas.items():
                self._insert_record(record, "Agenda", url, record.agenda_title)
            for url, record in minutes.items():
                self._insert_record(record, "Minutes", url, record.minutes_title)

    def source_check_results(self, run_id: str | None = None) -> list[SourceCheckResult]:
        check_run_id = run_id or make_run_id()
        body_slugs = set(self.stats.body_stats)
        if self.body_filter_label:
            body_slugs.add(self.body_filter_label)
        if self.body_filter is None:
            body_slugs.update(CIVICPLUS_PRIORITY_BODIES)

        results: list[SourceCheckResult] = []
        for body_slug in sorted(body_slugs):
            body_stats = self.stats.body_stats.get(body_slug, BodyScrapeStats())
            result = SourceCheckResult(
                run_id=check_run_id,
                source_key=source_key(SCRAPER_NAME, body_slug),
                scraper_name=SCRAPER_NAME,
                body_slug=body_slug,
                check_mode=check_mode(dry_run=self.dry_run, recent_only=self.recent_only),
                meetings_found=body_stats.meetings_found,
                documents_found=body_stats.documents_found,
                documents_inserted=body_stats.documents_inserted,
                documents_skipped=body_stats.documents_skipped,
                errors=body_stats.errors.copy(),
                latest_document_date=body_stats.latest_document_date,
                latest_source_url=body_stats.latest_source_url,
                association_issues=self.association_issues.copy() if self.pilot else {},
            )
            if self.stats.errors and not self.stats.body_stats:
                result.errors.extend(self.stats.errors)
            results.append(result.finish())
        return results

    def record_source_checks(self, run_id: str | None = None) -> list[SourceCheckResult]:
        if self.dry_run:
            return []
        results = self.source_check_results(run_id=run_id)
        for result in results:
            record_source_check_result(self.db, result)
        return results


# ── CLI ───────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scrape Plainville CivicPlus Agenda Center into the transparency DB.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--body", metavar="TEXT", help="Filter by body name (case-insensitive)")
    parser.add_argument("--year", metavar="YEAR", type=int, help="Filter to a single year")
    parser.add_argument(
        "--dry-run", action="store_true", help="Log what would be inserted; no DB writes"
    )
    parser.add_argument(
        "--db-path", metavar="PATH", default="plainville.db", help="SQLite database path"
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
    )
    args = parser.parse_args()

    logger = setup_logging(args.log_level)
    logger.info(
        "Starting CivicPlus scraper  body=%r  year=%s  dry_run=%s",
        args.body,
        args.year,
        args.dry_run,
    )

    try:
        db = get_db(args.db_path)
    except Exception as exc:
        logger.error("Could not open database: %s", exc)
        sys.exit(1)

    try:
        scraper = CivicPlusScraper(
            db=db,
            dry_run=args.dry_run,
            body_filter=args.body,
            year_filter=args.year,
        )
        stats = scraper.run()
        scraper.record_source_checks()
    finally:
        db.close()

    print("\n-- Run summary --------------------------------------------------")
    print(f"  Categories found    : {stats.categories_found}")
    print(f"  Meetings found      : {stats.meetings_found}")
    print(f"  Documents inserted  : {stats.documents_inserted}")
    print(f"  Skipped (dedup)     : {stats.documents_skipped_dedup}")
    print(f"  Errors              : {len(stats.errors)}")
    if stats.errors:
        print("\n  Errors:")
        for err in stats.errors[:20]:
            print(f"    {err}")
        if len(stats.errors) > 20:
            print(f"    ... and {len(stats.errors) - 20} more (see log)")
    print()


if __name__ == "__main__":
    main()
