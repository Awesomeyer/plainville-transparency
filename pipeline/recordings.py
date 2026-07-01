"""Metadata-only recording queue commands for v3.6."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Iterable

from pipeline.db import DB, get_db, insert_or_update_meeting_recording, list_recording_queue

logger = logging.getLogger(__name__)

KP_BODY_SLUG = "King Philip School Committee"
SUPPORTED_BODIES = (KP_BODY_SLUG,)


def _meeting_video_to_recording_row(video: dict) -> dict:
    return {
        "meeting_video_id": video["id"],
        "body_slug": video["body_slug"],
        "meeting_date": video.get("meeting_date"),
        "title": video["title"],
        "provider": video["video_provider"],
        "provider_id": video["provider_id"],
        "page_url": video["source_url"],
        "thumbnail_url": video.get("thumbnail_url"),
    }


def _select_meeting_videos(
    db: DB,
    *,
    body_slug: str,
    include_baseline: bool = False,
    limit: int | None = None,
) -> list[dict]:
    params: list[object] = [body_slug]
    where = "WHERE body_slug = ?"
    if not include_baseline:
        where += " AND baseline_seen = 0"
    limit_clause = ""
    if limit is not None:
        limit_clause = " LIMIT ?"
        params.append(limit)

    return db.fetchall(
        f"""
        SELECT *
        FROM meeting_videos
        {where}
        ORDER BY meeting_date DESC, first_seen_at DESC, id DESC
        {limit_clause}
        """,
        tuple(params),
    )


def discover_recording_metadata(
    db: DB,
    *,
    body_slug: str = KP_BODY_SLUG,
    include_baseline: bool = False,
    limit: int | None = None,
    dry_run: bool = False,
) -> list[dict]:
    """
    Create recording metadata rows from existing meeting_videos rows.

    This function does not fetch media, inspect captions, transcribe audio, summarize,
    send email, or run source scrapers. By default it avoids historical baseline rows.
    """
    if body_slug not in SUPPORTED_BODIES:
        raise ValueError(f"Unsupported recording body: {body_slug}")

    videos = _select_meeting_videos(
        db,
        body_slug=body_slug,
        include_baseline=include_baseline,
        limit=limit,
    )
    recordings: list[dict] = []
    for video in videos:
        row = _meeting_video_to_recording_row(video)
        if dry_run:
            recordings.append(row)
            continue

        recording_id = insert_or_update_meeting_recording(db, row)
        recordings.append({"id": recording_id, **row})

    action = "would create or refresh" if dry_run else "created or refreshed"
    logger.info(
        "Recording metadata: %s %d %s row(s)%s",
        action,
        len(recordings),
        body_slug,
        " including baseline videos" if include_baseline else "",
    )
    return recordings


def print_recordings(recordings: Iterable[dict], *, as_json: bool = False) -> None:
    rows = list(recordings)
    if as_json:
        print(json.dumps(rows, indent=2))
        return

    if not rows:
        print("No recording metadata rows.")
        return
    for row in rows:
        date = row.get("meeting_date") or "date unknown"
        provider = row.get("provider") or row.get("video_provider")
        status = row.get("transcript_status", "not_started")
        print(f"#{row.get('id', 'new')} {date} | {provider} | {status} | {row['title']}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Manage v3.6 recording metadata without media download or transcription."
    )
    parser.add_argument("--db-path", default="plainville.db", help="SQLite DB file path")
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover_parser = subparsers.add_parser(
        "discover",
        help="Create recording metadata from existing meeting_videos rows.",
    )
    discover_parser.add_argument("--body", choices=SUPPORTED_BODIES, default=KP_BODY_SLUG)
    discover_parser.add_argument(
        "--include-baseline",
        action="store_true",
        help="Include historical baseline videos; off by default to avoid backfill.",
    )
    discover_parser.add_argument("--limit", type=int, help="Limit selected meeting videos.")
    discover_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print candidate metadata without writing to the database.",
    )
    discover_parser.add_argument("--json", action="store_true", help="Emit JSON rows.")

    queue_parser = subparsers.add_parser(
        "queue",
        help="Show recording metadata rows still awaiting transcript work.",
    )
    queue_parser.add_argument("--body", choices=SUPPORTED_BODIES, default=KP_BODY_SLUG)
    queue_parser.add_argument("--limit", type=int, help="Limit queued rows.")
    queue_parser.add_argument("--json", action="store_true", help="Emit JSON rows.")

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    db = get_db(args.db_path)
    try:
        if args.command == "discover":
            recordings = discover_recording_metadata(
                db,
                body_slug=args.body,
                include_baseline=args.include_baseline,
                limit=args.limit,
                dry_run=args.dry_run,
            )
            print_recordings(recordings, as_json=args.json)
        elif args.command == "queue":
            recordings = list_recording_queue(db, body_slug=args.body, limit=args.limit)
            print_recordings(recordings, as_json=args.json)
    finally:
        db.close()


if __name__ == "__main__":
    main()
