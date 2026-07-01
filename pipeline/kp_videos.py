from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from urllib.parse import urlparse, urlunparse

import requests

from pipeline.db import DB, count_meeting_videos, insert_or_update_meeting_video

logger = logging.getLogger(__name__)

BODY_SLUG = "King Philip School Committee"
PROVIDER = "dacast"
TELVUE_PROVIDER = "telvue"
KP_PAGE_URL = "https://wrenthamcable8.com/kp-school-committee"
PLAYLIST_INFO_URL = "https://playback.dacast.com/content/info"
TELVUE_PLAYER_BASE_URL = "https://videoplayer.telvue.com/player/LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui"
TELVUE_KP_PLAYLIST_ID = "11739"
_DACAST_IFRAME_RE = re.compile(
    r"https://iframe\.dacast\.com/playlist/(?P<account>[a-f0-9-]+)/(?P<playlist>[a-f0-9-]+)",
    re.IGNORECASE,
)
_TELVUE_MEDIA_URL_RE = re.compile(
    r"(?P<base>https://videoplayer\.telvue\.com/player/[^/]+/media/(?P<media_id>\d+))",
    re.IGNORECASE,
)
_TELVUE_PLAYLIST_RE = re.compile(
    r"Player\.setupData\['playlist'\]\s*=\s*(?P<playlist>\[[^\r\n]+?\]);",
    re.IGNORECASE,
)
_HTML_TITLE_RE = re.compile(r"<title[^>]*>(?P<title>.*?)</title>", re.IGNORECASE | re.DOTALL)
_TELVUE_PLAYLIST_ITEM_RE = re.compile(
    r'<li class="[^"]*\bcollection-item\b[^"]*">(?P<body>.*?)</li>',
    re.IGNORECASE | re.DOTALL,
)
_TELVUE_PLAYLIST_HREF_RE = re.compile(
    r'href="(?P<href>/player/[^"]+/playlists/(?P<playlist_id>\d+)/media/(?P<media_id>\d+))"',
    re.IGNORECASE,
)
_TELVUE_TITLE_RE = re.compile(
    r'<span class="[^"]*\btitle\b[^"]*">(?P<title>.*?)</span>',
    re.IGNORECASE | re.DOTALL,
)
_TELVUE_THUMBNAIL_RE = re.compile(
    r'<img class="[^"]*\bvideo-thumbnail\b[^"]*"[^>]+src="(?P<src>[^"]+)"',
    re.IGNORECASE | re.DOTALL,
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
    video_provider: str = PROVIDER

    def to_row(self) -> dict:
        return {
            "body_slug": BODY_SLUG,
            "meeting_date": self.meeting_date,
            "title": self.title,
            "source_url": self.source_url,
            "video_provider": self.video_provider,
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


def _clean_title(title: str) -> str:
    return re.sub(r"\s+", " ", unescape(title)).strip()


def _telvue_source_url(url: str, media_id: str) -> str:
    match = _TELVUE_MEDIA_URL_RE.search(url)
    if match:
        return match.group("base")

    parsed = urlparse(url)
    if parsed.netloc.lower() == "videoplayer.telvue.com":
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return url


def _extract_telvue_playlist_item(page_html: str) -> dict:
    match = _TELVUE_PLAYLIST_RE.search(page_html)
    if not match:
        return {}
    try:
        playlist = json.loads(match.group("playlist"))
    except json.JSONDecodeError:
        logger.warning("Could not parse TelVue playlist metadata")
        return {}
    if not isinstance(playlist, list) or not playlist:
        return {}
    first = playlist[0]
    return first if isinstance(first, dict) else {}


def _html_title(page_html: str) -> str | None:
    match = _HTML_TITLE_RE.search(page_html)
    if not match:
        return None
    title = _clean_title(match.group("title"))
    return title or None


def _telvue_media_id_from_url(url: str) -> str | None:
    match = _TELVUE_MEDIA_URL_RE.search(url)
    return match.group("media_id") if match else None


def _telvue_media_id_from_playlist(item: dict) -> str | None:
    raw_media_id = str(item.get("mediaid") or "")
    match = re.search(r"(?P<media_id>\d+)$", raw_media_id)
    return match.group("media_id") if match else None


def _absolute_telvue_url(path_or_url: str) -> str:
    if path_or_url.startswith("http"):
        return path_or_url
    parsed = urlparse(TELVUE_PLAYER_BASE_URL)
    return urlunparse((parsed.scheme, parsed.netloc, path_or_url, "", "", ""))


def resolve_telvue_meeting_video(
    video_url: str,
    *,
    timeout: int = 30,
    session: requests.Session | None = None,
) -> MeetingVideo:
    """Resolve one PEG/TelVue direct link into a KP meeting video record."""
    client = session or requests.Session()
    response = client.get(video_url, timeout=timeout)
    response.raise_for_status()

    resolved_url = getattr(response, "url", video_url)
    playlist_item = _extract_telvue_playlist_item(response.text)
    media_id = _telvue_media_id_from_url(resolved_url) or _telvue_media_id_from_playlist(
        playlist_item
    )
    if not media_id:
        raise ValueError("No TelVue media id found in video page")

    title = _clean_title(str(playlist_item.get("title") or "")) or _html_title(response.text)
    if not title:
        raise ValueError("No TelVue video title found in video page")

    thumbnail_url = playlist_item.get("image")
    if thumbnail_url:
        thumbnail_url = str(thumbnail_url)

    return MeetingVideo(
        title=title,
        provider_id=media_id,
        source_url=_telvue_source_url(resolved_url, media_id),
        meeting_date=_meeting_date_from_title(title),
        thumbnail_url=thumbnail_url,
        video_provider=TELVUE_PROVIDER,
    )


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


def _fetch_telvue_playlist_items(
    *,
    playlist_url: str | None = None,
    timeout: int = 30,
    session: requests.Session | None = None,
) -> list[MeetingVideo]:
    client = session or requests.Session()
    url = playlist_url or f"{TELVUE_PLAYER_BASE_URL}/playlists/{TELVUE_KP_PLAYLIST_ID}"
    response = client.get(url, timeout=timeout)
    response.raise_for_status()

    videos: list[MeetingVideo] = []
    seen_ids: set[str] = set()
    for item_match in _TELVUE_PLAYLIST_ITEM_RE.finditer(response.text):
        item_html = item_match.group("body")
        href_match = _TELVUE_PLAYLIST_HREF_RE.search(item_html)
        title_match = _TELVUE_TITLE_RE.search(item_html)
        if not href_match or not title_match:
            continue

        media_id = href_match.group("media_id")
        if media_id in seen_ids:
            continue
        seen_ids.add(media_id)

        thumbnail_match = _TELVUE_THUMBNAIL_RE.search(item_html)
        thumbnail_url = (
            _absolute_telvue_url(unescape(thumbnail_match.group("src")))
            if thumbnail_match
            else None
        )
        videos.append(
            MeetingVideo(
                title=_clean_title(title_match.group("title")),
                provider_id=media_id,
                source_url=f"{TELVUE_PLAYER_BASE_URL}/media/{media_id}",
                meeting_date=_meeting_date_from_title(title_match.group("title")),
                thumbnail_url=thumbnail_url,
                video_provider=TELVUE_PROVIDER,
            )
        )
    return videos


def _latest_known_kp_video_date(db: DB) -> str | None:
    row = db.fetchone(
        """
        SELECT MAX(meeting_date) AS latest
        FROM meeting_videos
        WHERE body_slug = ?
          AND meeting_date IS NOT NULL
        """,
        (BODY_SLUG,),
    )
    return str(row["latest"]) if row and row.get("latest") else None


def discover_kp_meeting_videos(db: DB, *, session: requests.Session | None = None) -> list[int]:
    """Fetch the current KP video playlist and record newly seen videos."""
    baseline_seen = count_meeting_videos(db, body_slug=BODY_SLUG) == 0
    videos = _fetch_playlist_items(session=session)
    ids = [
        insert_or_update_meeting_video(db, video.to_row(), baseline_seen=baseline_seen)
        for video in videos
    ]

    latest_known_date = _latest_known_kp_video_date(db)
    telvue_videos = _fetch_telvue_playlist_items(session=session)
    for video in telvue_videos:
        is_migrated_archive_item = bool(
            latest_known_date and video.meeting_date and video.meeting_date <= latest_known_date
        )
        ids.append(
            insert_or_update_meeting_video(
                db,
                video.to_row(),
                baseline_seen=is_migrated_archive_item,
            )
        )

    logger.info(
        "KP videos: recorded %d item(s)%s",
        len(ids),
        " as baseline" if baseline_seen else "",
    )
    return ids


def import_kp_meeting_video_url(
    db: DB,
    video_url: str,
    *,
    session: requests.Session | None = None,
    baseline_seen: bool = False,
) -> int:
    """Resolve and record one known KP meeting video URL."""
    video = resolve_telvue_meeting_video(video_url, session=session)
    video_id = insert_or_update_meeting_video(
        db,
        video.to_row(),
        baseline_seen=baseline_seen,
    )
    logger.info("KP videos: recorded %s video %r", video.video_provider, video.title)
    return video_id


def main() -> None:
    import argparse

    from pipeline.db import get_db

    parser = argparse.ArgumentParser(
        description="Discover or import KP School Committee videos from Wrentham Cable 8."
    )
    parser.add_argument("--db-path", default="plainville.db", help="SQLite DB file path")
    parser.add_argument(
        "--add-url",
        help="Resolve and record one known KP PEG/TelVue direct video URL",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Resolve video metadata without writing to the database",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    db = get_db(args.db_path)
    try:
        if args.add_url:
            video = resolve_telvue_meeting_video(args.add_url)
            if args.dry_run:
                logger.info(
                    "[dry-run] Would record KP video: %r (%s)",
                    video.title,
                    video.source_url,
                )
            else:
                insert_or_update_meeting_video(db, video.to_row(), baseline_seen=False)
                logger.info("KP videos: recorded %s video %r", video.video_provider, video.title)
        else:
            discover_kp_meeting_videos(db)
    finally:
        db.close()


if __name__ == "__main__":
    main()
