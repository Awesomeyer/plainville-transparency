"""Metadata-only recording queue commands for v3.6."""

from __future__ import annotations

import argparse
import json
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from urllib.parse import urlparse

import requests

from pipeline.db import (
    DB,
    get_db,
    insert_or_update_meeting_recording,
    list_recording_queue,
    update_meeting_recording_status,
)

logger = logging.getLogger(__name__)

KP_BODY_SLUG = "King Philip School Committee"
SUPPORTED_BODIES = (KP_BODY_SLUG,)
TELVUE_PROVIDER = "telvue"
DEFAULT_SEGMENT_SECONDS = 600
KP_PHASE2_PILOT_PROVIDER_ID = "1026491"
_TELVUE_PLAYLIST_RE = re.compile(
    r"Player\.setupData\['playlist'\]\s*=\s*(?P<playlist>\[[\s\S]*?\]);",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CaptionProbeResult:
    recording_id: int
    provider: str
    provider_id: str
    page_url: str
    caption_found: bool
    track_count: int
    caption_tracks: tuple[dict, ...]
    transcript_status: str
    error_summary: str | None = None

    def to_row(self) -> dict:
        return {
            "recording_id": self.recording_id,
            "provider": self.provider,
            "provider_id": self.provider_id,
            "page_url": self.page_url,
            "caption_found": self.caption_found,
            "track_count": self.track_count,
            "caption_tracks": list(self.caption_tracks),
            "transcript_status": self.transcript_status,
            "error_summary": self.error_summary,
        }


@dataclass(frozen=True)
class PilotSelectionResult:
    recording_id: int
    provider: str
    provider_id: str
    page_url: str
    previous_status: str
    transcript_status: str
    error_summary: str
    dry_run: bool = False

    def to_row(self) -> dict:
        return {
            "recording_id": self.recording_id,
            "provider": self.provider,
            "provider_id": self.provider_id,
            "page_url": self.page_url,
            "previous_status": self.previous_status,
            "transcript_status": self.transcript_status,
            "error_summary": self.error_summary,
            "dry_run": self.dry_run,
        }


@dataclass(frozen=True)
class AudioPlanResult:
    recording_id: int
    provider: str
    provider_id: str
    page_url: str
    transcript_status: str
    artifact_dir: str
    segment_seconds: int
    duration_seconds: int | None
    estimated_segment_count: int | None
    media_url_advertised: bool
    media_url_host: str | None
    media_url_requested: bool = False
    dry_run: bool = True

    def to_row(self) -> dict:
        return {
            "recording_id": self.recording_id,
            "provider": self.provider,
            "provider_id": self.provider_id,
            "page_url": self.page_url,
            "transcript_status": self.transcript_status,
            "artifact_dir": self.artifact_dir,
            "segment_seconds": self.segment_seconds,
            "duration_seconds": self.duration_seconds,
            "estimated_segment_count": self.estimated_segment_count,
            "media_url_advertised": self.media_url_advertised,
            "media_url_host": self.media_url_host,
            "media_url_requested": self.media_url_requested,
            "dry_run": self.dry_run,
        }


@dataclass(frozen=True)
class PilotArtifactResult:
    recording_id: int
    provider: str
    provider_id: str
    page_url: str
    artifact_dir: str
    source_json_path: str
    segments_dir: str
    duration_seconds: int | None
    media_url_host: str | None
    media_manifest_requested: bool
    media_manifest_path: str | None
    media_manifest_line_count: int | None
    transcript_content_created: bool = False
    dry_run: bool = False

    def to_row(self) -> dict:
        return {
            "recording_id": self.recording_id,
            "provider": self.provider,
            "provider_id": self.provider_id,
            "page_url": self.page_url,
            "artifact_dir": self.artifact_dir,
            "source_json_path": self.source_json_path,
            "segments_dir": self.segments_dir,
            "duration_seconds": self.duration_seconds,
            "media_url_host": self.media_url_host,
            "media_manifest_requested": self.media_manifest_requested,
            "media_manifest_path": self.media_manifest_path,
            "media_manifest_line_count": self.media_manifest_line_count,
            "transcript_content_created": self.transcript_content_created,
            "dry_run": self.dry_run,
        }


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


def _select_one_recording(
    db: DB,
    *,
    recording_id: int | None = None,
    provider_id: str | None = None,
) -> dict:
    if (recording_id is None) == (provider_id is None):
        raise ValueError("Specify exactly one of recording_id or provider_id")

    if recording_id is not None:
        row = db.fetchone("SELECT * FROM meeting_recordings WHERE id = ?", (recording_id,))
    else:
        row = db.fetchone(
            "SELECT * FROM meeting_recordings WHERE provider_id = ?",
            (provider_id,),
        )
    if not row:
        raise ValueError("Recording metadata row not found")
    return row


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
    item = playlist[0]
    return item if isinstance(item, dict) else {}


def _telvue_caption_tracks(playlist_item: dict) -> tuple[dict, ...]:
    tracks = playlist_item.get("tracks")
    if not isinstance(tracks, list):
        return ()

    caption_tracks: list[dict] = []
    for track in tracks:
        if not isinstance(track, dict):
            continue
        kind = str(track.get("kind") or "").lower()
        label = str(track.get("label") or track.get("name") or "").lower()
        file_url = str(track.get("file") or track.get("src") or "")
        if kind in {"captions", "subtitles"} or "caption" in label or "subtitle" in label:
            caption_tracks.append(
                {
                    key: value
                    for key, value in {
                        "kind": track.get("kind"),
                        "label": track.get("label") or track.get("name"),
                        "file": file_url or None,
                    }.items()
                    if value
                }
            )
    return tuple(caption_tracks)


def _slugify_path_part(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "unknown"


def _artifact_dir_for_recording(
    recording: dict,
    *,
    artifact_root: str | Path = "artifacts",
) -> str:
    body_slug = _slugify_path_part(str(recording["body_slug"]))
    meeting_date = recording.get("meeting_date") or "date-unknown"
    return str(Path(artifact_root) / "recordings" / body_slug / str(meeting_date))


def _artifact_paths_for_recording(
    recording: dict,
    *,
    artifact_root: str | Path = "artifacts",
) -> dict[str, Path]:
    artifact_dir = Path(_artifact_dir_for_recording(recording, artifact_root=artifact_root))
    return {
        "artifact_dir": artifact_dir,
        "source_json": artifact_dir / "source.json",
        "segments_dir": artifact_dir / "segments",
        "media_manifest": artifact_dir / "media.master.m3u8",
    }


def _optional_positive_int(value: object) -> int | None:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def probe_caption_availability(
    db: DB,
    *,
    recording_id: int | None = None,
    provider_id: str | None = None,
    dry_run: bool = False,
    timeout: int = 30,
    session: requests.Session | None = None,
) -> CaptionProbeResult:
    """
    Inspect one recording page for advertised caption tracks.

    This fetches only the provider page metadata. It does not request media playlists,
    download media, transcribe audio, summarize, send email, or publish content.
    """
    recording = _select_one_recording(db, recording_id=recording_id, provider_id=provider_id)
    if recording["provider"] != TELVUE_PROVIDER:
        raise ValueError(
            f"Unsupported recording provider for caption probe: {recording['provider']}"
        )

    client = session or requests.Session()
    response = client.get(recording["page_url"], timeout=timeout)
    response.raise_for_status()

    playlist_item = _extract_telvue_playlist_item(response.text)
    if not playlist_item:
        result = CaptionProbeResult(
            recording_id=int(recording["id"]),
            provider=recording["provider"],
            provider_id=recording["provider_id"],
            page_url=recording["page_url"],
            caption_found=False,
            track_count=0,
            caption_tracks=(),
            transcript_status="failed",
            error_summary="Caption probe failed: TelVue playlist metadata was not found.",
        )
    else:
        raw_tracks = playlist_item.get("tracks")
        track_count = len(raw_tracks) if isinstance(raw_tracks, list) else 0
        caption_tracks = _telvue_caption_tracks(playlist_item)
        caption_found = bool(caption_tracks)
        result = CaptionProbeResult(
            recording_id=int(recording["id"]),
            provider=recording["provider"],
            provider_id=recording["provider_id"],
            page_url=recording["page_url"],
            caption_found=caption_found,
            track_count=track_count,
            caption_tracks=caption_tracks,
            transcript_status="caption_found" if caption_found else recording["transcript_status"],
            error_summary=(
                f"Caption probe found {len(caption_tracks)} advertised caption track(s)."
                if caption_found
                else "Caption probe found no advertised caption tracks in provider metadata."
            ),
        )

    if not dry_run:
        update_meeting_recording_status(
            db,
            result.recording_id,
            transcript_status=result.transcript_status,
            error_summary=result.error_summary,
        )
    return result


def select_recording_pilot(
    db: DB,
    *,
    recording_id: int | None = None,
    provider_id: str | None = None,
    dry_run: bool = False,
) -> PilotSelectionResult:
    """
    Mark one recording as intentionally selected for a future audio pilot.

    This is a queue metadata marker only. It does not fetch provider pages, request media
    playlists, download media, transcribe audio, summarize, send email, or publish content.
    """
    recording = _select_one_recording(db, recording_id=recording_id, provider_id=provider_id)
    previous_status = str(recording["transcript_status"])
    if previous_status in {"transcribed", "skipped"}:
        raise ValueError(f"Cannot select {previous_status} recording for pilot")

    marker = "Selected for one-recording v3.6 audio pilot; media not downloaded."
    prior_note = recording.get("error_summary")
    error_summary = f"{prior_note} {marker}" if prior_note else marker
    result = PilotSelectionResult(
        recording_id=int(recording["id"]),
        provider=recording["provider"],
        provider_id=recording["provider_id"],
        page_url=recording["page_url"],
        previous_status=previous_status,
        transcript_status="queued",
        error_summary=error_summary,
        dry_run=dry_run,
    )

    if not dry_run:
        update_meeting_recording_status(
            db,
            result.recording_id,
            transcript_status=result.transcript_status,
            error_summary=result.error_summary,
        )
    return result


def plan_audio_pilot(
    db: DB,
    *,
    recording_id: int | None = None,
    provider_id: str | None = None,
    segment_seconds: int = DEFAULT_SEGMENT_SECONDS,
    timeout: int = 30,
    session: requests.Session | None = None,
) -> AudioPlanResult:
    """
    Plan audio-pilot metadata for one selected recording without media access.

    This fetches only the provider page metadata. It does not request media playlists,
    download media, extract audio, transcribe, summarize, send email, or publish content.
    """
    if segment_seconds <= 0:
        raise ValueError("segment_seconds must be positive")

    recording = _select_one_recording(db, recording_id=recording_id, provider_id=provider_id)
    if recording["provider"] != TELVUE_PROVIDER:
        raise ValueError(f"Unsupported recording provider for audio plan: {recording['provider']}")
    if recording["transcript_status"] != "queued":
        raise ValueError("Recording must be queued before planning audio pilot work")

    client = session or requests.Session()
    response = client.get(recording["page_url"], timeout=timeout)
    response.raise_for_status()

    playlist_item = _extract_telvue_playlist_item(response.text)
    if not playlist_item:
        raise ValueError("TelVue playlist metadata was not found")

    duration_seconds = _optional_positive_int(playlist_item.get("duration"))
    media_url = str(playlist_item.get("file") or "")
    media_url_host = urlparse(media_url).netloc or None
    estimated_segment_count = (
        ceil(duration_seconds / segment_seconds) if duration_seconds is not None else None
    )

    return AudioPlanResult(
        recording_id=int(recording["id"]),
        provider=recording["provider"],
        provider_id=recording["provider_id"],
        page_url=recording["page_url"],
        transcript_status=recording["transcript_status"],
        artifact_dir=_artifact_dir_for_recording(recording),
        segment_seconds=segment_seconds,
        duration_seconds=duration_seconds,
        estimated_segment_count=estimated_segment_count,
        media_url_advertised=bool(media_url),
        media_url_host=media_url_host,
    )


def prepare_pilot_artifacts(
    db: DB,
    *,
    recording_id: int | None = None,
    provider_id: str | None = None,
    fetch_media_manifest: bool = False,
    dry_run: bool = False,
    artifact_root: str | Path = "artifacts",
    timeout: int = 30,
    session: requests.Session | None = None,
) -> PilotArtifactResult:
    """
    Prepare local artifacts for the one approved v3.6 Phase 2 pilot recording.

    This is intentionally scoped to provider_id 1026491. It may request the HLS master
    manifest only when fetch_media_manifest is true, but it does not download media
    segments, extract audio, transcribe, summarize, send email, publish content, or change
    scheduler behavior.
    """
    recording = _select_one_recording(db, recording_id=recording_id, provider_id=provider_id)
    if recording["provider"] != TELVUE_PROVIDER:
        raise ValueError(
            f"Unsupported recording provider for pilot artifacts: {recording['provider']}"
        )
    if recording["provider_id"] != KP_PHASE2_PILOT_PROVIDER_ID:
        raise ValueError(f"Phase 2 pilot is limited to provider_id {KP_PHASE2_PILOT_PROVIDER_ID}")
    if recording["transcript_status"] != "queued":
        raise ValueError("Recording must be queued before preparing pilot artifacts")

    client = session or requests.Session()
    response = client.get(recording["page_url"], timeout=timeout)
    response.raise_for_status()

    playlist_item = _extract_telvue_playlist_item(response.text)
    if not playlist_item:
        raise ValueError("TelVue playlist metadata was not found")

    media_url = str(playlist_item.get("file") or "")
    media_url_host = urlparse(media_url).netloc or None
    duration_seconds = _optional_positive_int(playlist_item.get("duration"))
    paths = _artifact_paths_for_recording(recording, artifact_root=artifact_root)

    manifest_text: str | None = None
    media_manifest_line_count: int | None = None
    if fetch_media_manifest:
        if not media_url:
            raise ValueError("TelVue playlist metadata did not advertise a media URL")
        manifest_response = client.get(media_url, timeout=timeout)
        manifest_response.raise_for_status()
        manifest_text = manifest_response.text
        media_manifest_line_count = len(manifest_text.splitlines())

    if not dry_run:
        paths["artifact_dir"].mkdir(parents=True, exist_ok=True)
        paths["segments_dir"].mkdir(parents=True, exist_ok=True)
        source_payload = {
            "generated_at": datetime.now(UTC).isoformat(),
            "phase": "v3.6-phase-2-pilot",
            "recording_id": int(recording["id"]),
            "body_slug": recording["body_slug"],
            "meeting_date": recording.get("meeting_date"),
            "title": recording["title"],
            "provider": recording["provider"],
            "provider_id": recording["provider_id"],
            "page_url": recording["page_url"],
            "duration_seconds": duration_seconds,
            "media_url": media_url or None,
            "media_url_host": media_url_host,
            "media_manifest_requested": fetch_media_manifest,
            "media_manifest_path": (str(paths["media_manifest"]) if fetch_media_manifest else None),
            "media_segments_downloaded": False,
            "audio_extracted": False,
            "transcript_content_created": False,
            "summary_content_created": False,
            "notes": [
                "Local unpublished pilot artifact.",
                "No media segments were downloaded by this command.",
                "No audio extraction, transcription, summarization, email, or publishing occurred.",
            ],
        }
        paths["source_json"].write_text(
            json.dumps(source_payload, indent=2) + "\n",
            encoding="utf-8",
        )
        if manifest_text is not None:
            paths["media_manifest"].write_text(manifest_text, encoding="utf-8")

    return PilotArtifactResult(
        recording_id=int(recording["id"]),
        provider=recording["provider"],
        provider_id=recording["provider_id"],
        page_url=recording["page_url"],
        artifact_dir=str(paths["artifact_dir"]),
        source_json_path=str(paths["source_json"]),
        segments_dir=str(paths["segments_dir"]),
        duration_seconds=duration_seconds,
        media_url_host=media_url_host,
        media_manifest_requested=fetch_media_manifest,
        media_manifest_path=str(paths["media_manifest"]) if fetch_media_manifest else None,
        media_manifest_line_count=media_manifest_line_count,
        dry_run=dry_run,
    )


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


def print_caption_probe(result: CaptionProbeResult, *, as_json: bool = False) -> None:
    row = result.to_row()
    if as_json:
        print(json.dumps(row, indent=2))
        return

    status = "captions found" if result.caption_found else "no captions advertised"
    print(
        f"#{result.recording_id} {result.provider}/{result.provider_id}: "
        f"{status} ({result.track_count} track(s)); status={result.transcript_status}"
    )


def print_pilot_selection(result: PilotSelectionResult, *, as_json: bool = False) -> None:
    row = result.to_row()
    if as_json:
        print(json.dumps(row, indent=2))
        return

    action = "would select" if result.dry_run else "selected"
    print(
        f"#{result.recording_id} {result.provider}/{result.provider_id}: "
        f"{action} for pilot; status={result.transcript_status}"
    )


def print_audio_plan(result: AudioPlanResult, *, as_json: bool = False) -> None:
    row = result.to_row()
    if as_json:
        print(json.dumps(row, indent=2))
        return

    media = "media URL advertised" if result.media_url_advertised else "no media URL advertised"
    print(
        f"#{result.recording_id} {result.provider}/{result.provider_id}: "
        f"{media}; artifacts={result.artifact_dir}; "
        f"segment={result.segment_seconds}s; segments={result.estimated_segment_count}"
    )


def print_pilot_artifacts(result: PilotArtifactResult, *, as_json: bool = False) -> None:
    row = result.to_row()
    if as_json:
        print(json.dumps(row, indent=2))
        return

    manifest = (
        f"manifest={result.media_manifest_path}"
        if result.media_manifest_requested
        else "manifest not requested"
    )
    print(
        f"#{result.recording_id} {result.provider}/{result.provider_id}: "
        f"artifacts={result.artifact_dir}; {manifest}; transcript content created=no"
    )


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

    captions_parser = subparsers.add_parser(
        "inspect-captions",
        help="Inspect one recording page for advertised caption tracks only.",
    )
    selector = captions_parser.add_mutually_exclusive_group(required=True)
    selector.add_argument("--recording-id", type=int, help="meeting_recordings.id to inspect.")
    selector.add_argument("--provider-id", help="Provider media id to inspect.")
    captions_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print caption metadata without updating the queue row.",
    )
    captions_parser.add_argument("--json", action="store_true", help="Emit JSON result.")

    pilot_parser = subparsers.add_parser(
        "select-pilot",
        help="Mark one recording as selected for a future audio pilot without media access.",
    )
    pilot_selector = pilot_parser.add_mutually_exclusive_group(required=True)
    pilot_selector.add_argument("--recording-id", type=int, help="meeting_recordings.id to mark.")
    pilot_selector.add_argument("--provider-id", help="Provider media id to mark.")
    pilot_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the pilot marker without updating the queue row.",
    )
    pilot_parser.add_argument("--json", action="store_true", help="Emit JSON result.")

    audio_parser = subparsers.add_parser(
        "plan-audio",
        help="Plan one selected recording's audio pilot without requesting media.",
    )
    audio_selector = audio_parser.add_mutually_exclusive_group(required=True)
    audio_selector.add_argument("--recording-id", type=int, help="meeting_recordings.id to plan.")
    audio_selector.add_argument("--provider-id", help="Provider media id to plan.")
    audio_parser.add_argument(
        "--segment-seconds",
        type=int,
        default=DEFAULT_SEGMENT_SECONDS,
        help="Proposed segment size for a future audio extraction pilot.",
    )
    audio_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Accepted for clarity; this command is always read-only.",
    )
    audio_parser.add_argument("--json", action="store_true", help="Emit JSON result.")

    artifacts_parser = subparsers.add_parser(
        "prepare-pilot-artifacts",
        help="Prepare local unpublished artifacts for the one approved Phase 2 pilot.",
    )
    artifacts_selector = artifacts_parser.add_mutually_exclusive_group(required=True)
    artifacts_selector.add_argument(
        "--recording-id",
        type=int,
        help="meeting_recordings.id to prepare; must be provider_id 1026491.",
    )
    artifacts_selector.add_argument(
        "--provider-id",
        help="Provider media id to prepare; Phase 2 is limited to 1026491.",
    )
    artifacts_parser.add_argument(
        "--fetch-media-manifest",
        action="store_true",
        help="Request and save only the advertised HLS master manifest; no media segments.",
    )
    artifacts_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report artifact paths without writing files or requesting the media manifest.",
    )
    artifacts_parser.add_argument("--json", action="store_true", help="Emit JSON result.")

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
        elif args.command == "inspect-captions":
            result = probe_caption_availability(
                db,
                recording_id=args.recording_id,
                provider_id=args.provider_id,
                dry_run=args.dry_run,
            )
            print_caption_probe(result, as_json=args.json)
        elif args.command == "select-pilot":
            result = select_recording_pilot(
                db,
                recording_id=args.recording_id,
                provider_id=args.provider_id,
                dry_run=args.dry_run,
            )
            print_pilot_selection(result, as_json=args.json)
        elif args.command == "plan-audio":
            result = plan_audio_pilot(
                db,
                recording_id=args.recording_id,
                provider_id=args.provider_id,
                segment_seconds=args.segment_seconds,
            )
            print_audio_plan(result, as_json=args.json)
        elif args.command == "prepare-pilot-artifacts":
            result = prepare_pilot_artifacts(
                db,
                recording_id=args.recording_id,
                provider_id=args.provider_id,
                fetch_media_manifest=args.fetch_media_manifest and not args.dry_run,
                dry_run=args.dry_run,
            )
            print_pilot_artifacts(result, as_json=args.json)
    finally:
        db.close()


if __name__ == "__main__":
    main()
