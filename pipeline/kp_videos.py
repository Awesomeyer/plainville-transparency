"""Discover King Philip School Committee meeting videos from Wrentham Cable 8."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime

import requests

from pipeline.db import DB, count_meeting_videos, insert_or_update_meeting_video

logger = logging.getLogger(__name__)

BODY_SLUG = "King Philip School Committee"
PROVIDER = "dacast"
KP_PAGE_URL = "https://wrenthamcable8.com/kp-school-committee"
PLAYLIST_INFO_URL = "https://playback.dacast.com/content/info"
_DACAST_IFRAME_RE = re.compile(
    r"https://iframe\.dacast\.com/playlist/(?P<account>[a-f0-9-]+)/(?P<playlist>[a-f0-9-]+)",
    re.IGNORECASE,
)
_DATE_PATTERNS = (
    re.compile(
        r"(?P<month>January|February|March|April|May|June|July|August|September|"
        r"October|November|December)\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?[,]?\s+"
        r"(?P<year>\d{4})",
        re.IGNORECASE,
    ),
)
_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


@dataclass(frozen=True)
class MeetingVideo:
    title: str
    provider_id: str
    source_url: str
    meeting_date: str | None = None
    thumbnail_url: str | None = None

    def to_row(self) -> dict:
        return {
            "body_slug": BODY_SLUG,
            "meeting_date": self.meeting_date,
            "title": self.title,
            "source_url": self.source_url,
            "video_provider": PROVIDER,
            "provider_id": self.provider_id,
            "thumbnail_url": self.thumbnail_url,
        }


def _extract_playlist_content_id(page_html: str) -> str:
    match = _DACAST_IFRAME_RE.search(page_html)
    if not match:
        raise ValueError("No Dacast playlist iframe found on KP video page")
    return f"{match.group('account')}-playlist-{match.group('playlist')}"


def _meeting_date_from_title(title: str) -> str | None:
    for pattern in _DATE_PATTERNS:
        match = pattern.search(title)
        if match:
            month = _MONTHS[match.group("month").lower()]
            day = int(match.group("day"))
            year = int(match.group("year"))
            return datetime(year, month, day).date().isoformat()
    return None


def _video_url_from_provider_id(provider_id: str) -> str:
    prefix = provider_id.split("-vod-", 1)[0]
    vod_id = provider_id.split("-vod-", 1)[1]
    return f"https://iframe.dacast.com/vod/{prefix}/{vod_id}"


def _fetch_playlist_items(
    *,
    kp_page_url: str = KP_PAGE_URL,
    timeout: int = 30,
    session: requests.Session | None = None,
) -> list[MeetingVideo]:
    client = session or requests.Session()
    page_response = client.get(kp_page_url, timeout=timeout)
    page_response.raise_for_status()

    content_id = _extract_playlist_content_id(page_response.text)
    info_response = client.get(
        PLAYLIST_INFO_URL,
        params={"contentId": content_id, "provider": "universe"},
        headers={"Referer": "https://iframe.dacast.com/"},
        timeout=timeout,
    )
    info_response.raise_for_status()
    payload = info_response.json()
    contents = (
        payload.get("contentInfo", {}).get("features", {}).get("playlist", {}).get("contents", [])
    )

    videos: list[MeetingVideo] = []
    for item in contents:
        provider_id = item.get("id")
        title = (item.get("title") or "").strip()
        if not provider_id or not title or "-vod-" not in provider_id:
            continue
        videos.append(
            MeetingVideo(
                title=title,
                provider_id=provider_id,
                source_url=_video_url_from_provider_id(provider_id),
                meeting_date=_meeting_date_from_title(title),
                thumbnail_url=item.get("thumbnailUrl"),
            )
        )
    return videos


def discover_kp_meeting_videos(db: DB, *, session: requests.Session | None = None) -> list[int]:
    """Fetch the current KP video playlist and record newly seen videos."""
    baseline_seen = count_meeting_videos(db, body_slug=BODY_SLUG) == 0
    videos = _fetch_playlist_items(session=session)
    ids = [
        insert_or_update_meeting_video(db, video.to_row(), baseline_seen=baseline_seen)
        for video in videos
    ]
    logger.info(
        "KP videos: recorded %d item(s)%s",
        len(ids),
        " as baseline" if baseline_seen else "",
    )
    return ids


def main() -> None:
    import argparse

    from pipeline.db import get_db

    parser = argparse.ArgumentParser(
        description="Discover KP School Committee videos from Wrentham Cable 8/Dacast."
    )
    parser.add_argument("--db-path", default="plainville.db", help="SQLite DB file path")
    args = parser.parse_args()

    db = get_db(args.db_path)
    try:
        discover_kp_meeting_videos(db)
    finally:
        db.close()


if __name__ == "__main__":
    main()
