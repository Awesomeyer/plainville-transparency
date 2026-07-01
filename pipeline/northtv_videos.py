"""Discover Plainville meeting videos from North TV."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from pipeline.db import DB, count_meeting_videos, insert_or_update_meeting_video

logger = logging.getLogger(__name__)

PROVIDER = "northtv"
NORTHTV_VIDEO_SOURCES = {
    "Select Board": "https://plainville.northtv.net/plainville-select-board",
    "Planning Board": "https://plainville.northtv.net/plainville-planning-board",
    "Plainville School Committee": "https://plainville.northtv.net/plainville-school-committee",
}
_DATE_RE = re.compile(r"(?P<month>\d{1,2})-(?P<day>\d{1,2})-(?P<year>\d{2,4})")
_MP4_RE = re.compile(r"https://[^\"']+?\.mp4", re.IGNORECASE)


@dataclass(frozen=True)
class NorthTVVideo:
    body_slug: str
    meeting_date: str
    title: str
    source_url: str
    provider_id: str
    mp4_url: str | None = None

    def to_row(self) -> dict:
        return {
            "body_slug": self.body_slug,
            "meeting_date": self.meeting_date,
            "title": self.title,
            "source_url": self.source_url,
            "video_provider": PROVIDER,
            "provider_id": self.provider_id,
        }


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", unescape(value)).strip()


def _parse_date_from_title(title: str) -> str | None:
    match = _DATE_RE.search(title)
    if not match:
        return None
    month = int(match.group("month"))
    day = int(match.group("day"))
    year = int(match.group("year"))
    if year < 100:
        year += 2000
    try:
        return datetime(year, month, day).date().isoformat()
    except ValueError:
        return None


def _provider_id_from_url(url: str) -> str:
    parsed = urlparse(url)
    return parsed.path.strip("/").replace("/", ":")


def _extract_mp4_url(page_html: str) -> str | None:
    match = _MP4_RE.search(page_html)
    return match.group(0) if match else None


def _title_matches_body(body_slug: str, title: str) -> bool:
    lower_title = title.lower()
    if body_slug == "Select Board":
        return "select board" in lower_title
    if body_slug == "Planning Board":
        return "planning board" in lower_title
    if body_slug == "Plainville School Committee":
        return "plainville school" in lower_title
    return True


def parse_northtv_index(body_slug: str, page_url: str, page_html: str) -> list[NorthTVVideo]:
    """Parse one North TV board archive page into meeting video records."""
    soup = BeautifulSoup(page_html, "html.parser")
    videos: list[NorthTVVideo] = []
    seen_urls: set[str] = set()

    for heading in soup.find_all(["h2", "h3"]):
        anchor = heading.find("a", href=True)
        if not anchor:
            continue
        title = _clean_text(heading.get_text(" ", strip=True))
        meeting_date = _parse_date_from_title(title)
        if not title or not meeting_date:
            continue
        if not _title_matches_body(body_slug, title):
            continue

        source_url = urljoin(page_url, anchor["href"])
        if source_url in seen_urls:
            continue
        seen_urls.add(source_url)
        videos.append(
            NorthTVVideo(
                body_slug=body_slug,
                meeting_date=meeting_date,
                title=title,
                source_url=source_url,
                provider_id=_provider_id_from_url(source_url),
            )
        )

    return videos


def fetch_northtv_videos(
    *,
    body_slug: str | None = None,
    timeout: int = 30,
    session: requests.Session | None = None,
) -> list[NorthTVVideo]:
    """Fetch configured North TV archive pages and return parsed video records."""
    client = session or requests.Session()
    selected_sources = {
        body: url
        for body, url in NORTHTV_VIDEO_SOURCES.items()
        if body_slug is None or body == body_slug
    }
    if body_slug and not selected_sources:
        raise ValueError(f"Unsupported North TV body: {body_slug}")

    videos: list[NorthTVVideo] = []
    for body, page_url in selected_sources.items():
        response = client.get(page_url, timeout=timeout)
        response.raise_for_status()
        videos.extend(parse_northtv_index(body, page_url, response.text))
    return videos


def resolve_northtv_episode_mp4(
    episode_url: str,
    *,
    timeout: int = 30,
    session: requests.Session | None = None,
) -> str | None:
    """Return the direct Cablecast MP4 URL from an episode page, if exposed."""
    client = session or requests.Session()
    response = client.get(episode_url, timeout=timeout)
    response.raise_for_status()
    return _extract_mp4_url(response.text)


def discover_northtv_meeting_videos(
    db: DB,
    *,
    body_slug: str | None = None,
    session: requests.Session | None = None,
    dry_run: bool = False,
) -> list[int]:
    """Fetch North TV board archives and record newly seen videos."""
    videos = fetch_northtv_videos(body_slug=body_slug, session=session)
    ids: list[int] = []

    baseline_by_body = {
        body: count_meeting_videos(db, body_slug=body) == 0
        for body in {video.body_slug for video in videos}
    }

    for video in videos:
        baseline_seen = baseline_by_body.get(video.body_slug, False)
        if dry_run:
            logger.info(
                "[dry-run] Would record %s video %s (%s)%s",
                video.body_slug,
                video.meeting_date,
                video.title,
                " as baseline" if baseline_seen else "",
            )
            continue
        ids.append(
            insert_or_update_meeting_video(
                db,
                video.to_row(),
                baseline_seen=baseline_seen,
            )
        )

    logger.info(
        "North TV videos: %s %d item(s)",
        "would record" if dry_run else "recorded",
        len(videos),
    )
    return ids


def main() -> None:
    import argparse

    from pipeline.db import get_db

    parser = argparse.ArgumentParser(
        description="Discover Plainville meeting videos from North TV."
    )
    parser.add_argument("--db-path", default="plainville.db", help="SQLite DB file path")
    parser.add_argument(
        "--body",
        choices=tuple(NORTHTV_VIDEO_SOURCES),
        help="Limit discovery to one North TV body",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List discovered videos without writing to the database",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    db = get_db(args.db_path)
    try:
        discover_northtv_meeting_videos(db, body_slug=args.body, dry_run=args.dry_run)
    finally:
        db.close()


if __name__ == "__main__":
    main()
