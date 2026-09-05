"""Metadata-only recording queue commands for v3.6."""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from urllib.parse import urljoin, urlparse

import imageio_ffmpeg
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
TELVUE_FFMPEG_HEADERS = "Referer: https://videoplayer.telvue.com/\r\nUser-Agent: Mozilla/5.0\r\n"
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


@dataclass(frozen=True)
class AudioSliceResult:
    recording_id: int
    provider: str
    provider_id: str
    input_manifest_url: str
    source_manifest_path: str
    slice_path: str
    slice_metadata_path: str
    start_seconds: int
    duration_seconds: int
    ffmpeg_exe: str
    ffmpeg_version: str
    full_media_downloaded: bool = False
    full_audio_extracted: bool = False
    transcription_performed: bool = False
    transcript_content_created: bool = False
    dry_run: bool = False

    def to_row(self) -> dict:
        return {
            "recording_id": self.recording_id,
            "provider": self.provider,
            "provider_id": self.provider_id,
            "input_manifest_url": self.input_manifest_url,
            "source_manifest_path": self.source_manifest_path,
            "slice_path": self.slice_path,
            "slice_metadata_path": self.slice_metadata_path,
            "start_seconds": self.start_seconds,
            "duration_seconds": self.duration_seconds,
            "ffmpeg_exe": self.ffmpeg_exe,
            "ffmpeg_version": self.ffmpeg_version,
            "full_media_downloaded": self.full_media_downloaded,
            "full_audio_extracted": self.full_audio_extracted,
            "transcription_performed": self.transcription_performed,
            "transcript_content_created": self.transcript_content_created,
            "dry_run": self.dry_run,
        }


@dataclass(frozen=True)
class EarlyReadPacketResult:
    recording_id: int
    provider: str
    provider_id: str
    meeting_date: str | None
    packet_path: str
    artifact_dir: str
    agenda_sections: tuple[str, ...]
    slices: tuple[tuple[int, int], ...]
    transcript_path: str | None
    backend: str
    model: str
    human_review_status: str
    dry_run: bool = False

    def to_row(self) -> dict:
        return {
            "recording_id": self.recording_id,
            "provider": self.provider,
            "provider_id": self.provider_id,
            "meeting_date": self.meeting_date,
            "packet_path": self.packet_path,
            "artifact_dir": self.artifact_dir,
            "agenda_sections": list(self.agenda_sections),
            "slices": [
                {"start_seconds": start, "end_seconds": end} for start, end in self.slices
            ],
            "transcript_path": self.transcript_path,
            "backend": self.backend,
            "model": self.model,
            "human_review_status": self.human_review_status,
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


def _parse_packet_slice(value: str) -> tuple[int, int]:
    match = re.fullmatch(r"\s*(\d+)\s*[-:]\s*(\d+)\s*", value)
    if not match:
        raise ValueError(f"Invalid slice {value!r}; use START-END seconds")
    start, end = (int(part) for part in match.groups())
    if end <= start:
        raise ValueError("Packet slice end must be greater than start")
    return start, end


def _packet_markdown(
    recording: dict,
    *,
    artifact_dir: Path,
    agenda_sections: tuple[str, ...],
    slices: tuple[tuple[int, int], ...],
    transcript_path: str | None,
    backend: str,
    model: str,
    human_review_status: str,
) -> str:
    section_lines = "\n".join(f"- {section}" for section in agenda_sections) or (
        "- [add agenda section]"
    )
    slice_lines = "\n".join(
        f"- {start}s–{end}s: transcript artifact [add path]"
        for start, end in slices
    ) or "- [add start]s–[add end]s: transcript artifact [add path]"
    return f"""# KP Meeting Early Read Packet Shell

Status: sampled, unofficial, incomplete; {human_review_status}.
Do not treat this packet as minutes or publish it.

## Recording provenance

- Body: {recording["body_slug"]}
- Meeting date: {recording.get("meeting_date") or "[unknown]"}
- Title: {recording["title"]}
- Provider: {recording["provider"]}
- Provider ID: {recording["provider_id"]}
- Source page: {recording["page_url"]}
- Meeting video ID: {recording.get("meeting_video_id") or "[not linked]"}
- Packet artifact directory: `{artifact_dir}`
- Queue transcript path: `{transcript_path or "[not recorded]"}`

## Review plan

Selected agenda sections or labels:

{section_lines}

Selected audio/transcript slices:

{slice_lines}

Backend metadata:

- Backend: {backend}
- Model/configuration: {model}
- Human review status: {human_review_status}
- Full-meeting transcription performed: no
- Paid/live transcription API called: no

## Candidate observations

Record only timestamped, evidence-shaped notes. Mark each as observation, inference, or
uncertainty; do not convert this packet into official minutes.

| Timestamp | Agenda label | Observation / inference | Confidence | Review status |
| --- | --- | --- | --- | --- |
| `[mm:ss]` | `[section]` | `[candidate observation]` | `[low/medium/high]` | `[review]` |

## Unresolved items

- Names or roles needing verification: [none recorded]
- Motions or votes needing verification: [none recorded]
- Action items needing verification: [none recorded]
- Other uncertainty: [none recorded]

## Review decision

- Human reviewer: [not yet assigned]
- Reviewed against recording: no
- Compared with official minutes: no
- Continue, revise, or park: [pending review]
"""


def create_early_read_packet(
    db: DB,
    *,
    recording_id: int | None = None,
    provider_id: str | None = None,
    agenda_sections: Iterable[str] = (),
    slices: Iterable[tuple[int, int]] = (),
    transcript_path: str | None = None,
    backend: str = "faster-whisper (planned/local)",
    model: str = "tiny.en (planned; not invoked)",
    human_review_status: str = "awaiting human review",
    artifact_root: str | Path = "artifacts",
    dry_run: bool = False,
) -> EarlyReadPacketResult:
    """Create one local, unpublished Early Read packet shell without media access."""
    recording = _select_one_recording(db, recording_id=recording_id, provider_id=provider_id)
    if recording["body_slug"] != KP_BODY_SLUG:
        raise ValueError(f"Phase 3 packet is limited to {KP_BODY_SLUG}")

    selected_sections = tuple(section.strip() for section in agenda_sections if section.strip())
    selected_slices = tuple(slices)
    for start, end in selected_slices:
        if start < 0 or end <= start:
            raise ValueError("Packet slices must have non-negative starts and end after start")

    artifact_dir = Path(_artifact_dir_for_recording(recording, artifact_root=artifact_root))
    packet_path = artifact_dir / "early-read-packet.md"
    markdown = _packet_markdown(
        recording,
        artifact_dir=artifact_dir,
        agenda_sections=selected_sections,
        slices=selected_slices,
        transcript_path=transcript_path or recording.get("transcript_path"),
        backend=backend,
        model=model,
        human_review_status=human_review_status,
    )
    if not dry_run:
        artifact_dir.mkdir(parents=True, exist_ok=True)
        packet_path.write_text(markdown, encoding="utf-8")

    return EarlyReadPacketResult(
        recording_id=int(recording["id"]),
        provider=recording["provider"],
        provider_id=recording["provider_id"],
        meeting_date=recording.get("meeting_date"),
        packet_path=str(packet_path),
        artifact_dir=str(artifact_dir),
        agenda_sections=selected_sections,
        slices=selected_slices,
        transcript_path=transcript_path or recording.get("transcript_path"),
        backend=backend,
        model=model,
        human_review_status=human_review_status,
        dry_run=dry_run,
    )


def _optional_positive_int(value: object) -> int | None:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _format_seconds_for_path(seconds: int) -> str:
    return f"{seconds:04d}"


def _ffmpeg_version_line(ffmpeg_exe: str) -> str:
    result = subprocess.run(
        [ffmpeg_exe, "-version"],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.splitlines()[0] if result.stdout else "ffmpeg version unknown"


def _select_lowest_bandwidth_variant(master_manifest_text: str, master_manifest_url: str) -> str:
    best_bandwidth: int | None = None
    best_uri: str | None = None
    pending_bandwidth: int | None = None

    for raw_line in master_manifest_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-I-FRAME-STREAM-INF"):
            continue
        if line.startswith("#EXT-X-STREAM-INF"):
            match = re.search(r"BANDWIDTH=(\d+)", line)
            pending_bandwidth = int(match.group(1)) if match else None
            continue
        if line.startswith("#"):
            continue
        if pending_bandwidth is None:
            continue
        if best_bandwidth is None or pending_bandwidth < best_bandwidth:
            best_bandwidth = pending_bandwidth
            best_uri = line
        pending_bandwidth = None

    if best_uri is None:
        raise ValueError("No media variant playlist found in master manifest")
    return urljoin(master_manifest_url, best_uri)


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


def extract_audio_slice(
    db: DB,
    *,
    recording_id: int | None = None,
    provider_id: str | None = None,
    start_seconds: int = 0,
    duration_seconds: int = 30,
    artifact_root: str | Path = "artifacts",
    dry_run: bool = False,
    ffmpeg_exe: str | None = None,
    runner=subprocess.run,
) -> AudioSliceResult:
    """
    Extract one short local audio slice for the approved provider_id 1026491 pilot.

    This uses the saved HLS master manifest plus the lowest-bandwidth media variant. It
    does not download the full meeting media, extract full-meeting audio, transcribe,
    summarize, send email, publish content, update transcript paths, or change scheduler
    behavior.
    """
    if start_seconds < 0:
        raise ValueError("start_seconds must be non-negative")
    if duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")

    recording = _select_one_recording(db, recording_id=recording_id, provider_id=provider_id)
    if recording["provider"] != TELVUE_PROVIDER:
        raise ValueError(f"Unsupported recording provider for audio slice: {recording['provider']}")
    if recording["provider_id"] != KP_PHASE2_PILOT_PROVIDER_ID:
        raise ValueError(f"Phase 2C is limited to provider_id {KP_PHASE2_PILOT_PROVIDER_ID}")
    if recording["transcript_status"] != "queued":
        raise ValueError("Recording must be queued before extracting an audio slice")

    paths = _artifact_paths_for_recording(recording, artifact_root=artifact_root)
    source_path = paths["source_json"]
    master_manifest_path = paths["media_manifest"]
    if not source_path.exists():
        raise ValueError(f"Pilot source artifact not found: {source_path}")
    if not master_manifest_path.exists():
        raise ValueError(f"Pilot master manifest artifact not found: {master_manifest_path}")

    source_payload = json.loads(source_path.read_text(encoding="utf-8"))
    master_manifest_url = str(source_payload.get("media_url") or "")
    if not master_manifest_url:
        raise ValueError("Pilot source artifact does not include media_url")
    variant_manifest_url = _select_lowest_bandwidth_variant(
        master_manifest_path.read_text(encoding="utf-8"),
        master_manifest_url,
    )

    ffmpeg_path = ffmpeg_exe or imageio_ffmpeg.get_ffmpeg_exe()
    version_line = _ffmpeg_version_line(ffmpeg_path)
    paths["segments_dir"].mkdir(parents=True, exist_ok=True)
    end_seconds = start_seconds + duration_seconds
    slice_path = (
        paths["segments_dir"]
        / f"{_format_seconds_for_path(start_seconds)}-{_format_seconds_for_path(end_seconds)}.wav"
    )
    metadata_path = slice_path.with_suffix(".json")

    command = [
        ffmpeg_path,
        "-hide_banner",
        "-y",
        "-ss",
        str(start_seconds),
        "-t",
        str(duration_seconds),
        "-headers",
        TELVUE_FFMPEG_HEADERS,
        "-i",
        variant_manifest_url,
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-acodec",
        "pcm_s16le",
        str(slice_path),
    ]

    if not dry_run:
        runner(command, check=True, capture_output=True, text=True)
        metadata = {
            "generated_at": datetime.now(UTC).isoformat(),
            "phase": "v3.6-phase-2c-audio-slice",
            "recording_id": int(recording["id"]),
            "provider": recording["provider"],
            "provider_id": recording["provider_id"],
            "source_manifest_path": str(master_manifest_path),
            "input_manifest_url": variant_manifest_url,
            "slice_path": str(slice_path),
            "start_seconds": start_seconds,
            "duration_seconds": duration_seconds,
            "ffmpeg_exe": ffmpeg_path,
            "ffmpeg_version": version_line,
            "ffmpeg_headers": "Referer and User-Agent only; required by TelVue/Akamai segments",
            "full_media_downloaded": False,
            "full_audio_extracted": False,
            "transcription_performed": False,
            "transcript_content_created": False,
            "summary_content_created": False,
            "db_transcript_path_updated": False,
            "db_summary_path_updated": False,
            "notes": [
                "Short local extraction plumbing proof only.",
                "Input is the lowest-bandwidth HLS media variant from the saved master manifest.",
                (
                    "No full-meeting media download, full audio extraction, transcription, "
                    "Gemini, email, scheduler change, or publishing occurred."
                ),
            ],
        }
        metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    return AudioSliceResult(
        recording_id=int(recording["id"]),
        provider=recording["provider"],
        provider_id=recording["provider_id"],
        input_manifest_url=variant_manifest_url,
        source_manifest_path=str(master_manifest_path),
        slice_path=str(slice_path),
        slice_metadata_path=str(metadata_path),
        start_seconds=start_seconds,
        duration_seconds=duration_seconds,
        ffmpeg_exe=ffmpeg_path,
        ffmpeg_version=version_line,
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


def print_audio_slice(result: AudioSliceResult, *, as_json: bool = False) -> None:
    row = result.to_row()
    if as_json:
        print(json.dumps(row, indent=2))
        return

    action = "would extract" if result.dry_run else "extracted"
    print(
        f"#{result.recording_id} {result.provider}/{result.provider_id}: "
        f"{action} {result.duration_seconds}s slice to {result.slice_path}; "
        "transcription performed=no"
    )


def print_early_read_packet(result: EarlyReadPacketResult, *, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(result.to_row(), indent=2))
        return
    action = "would create" if result.dry_run else "created"
    print(
        f"#{result.recording_id} {result.provider}/{result.provider_id}: "
        f"{action} local Early Read packet shell at {result.packet_path}"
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

    slice_parser = subparsers.add_parser(
        "extract-audio-slice",
        help="Extract one short local audio slice for the approved Phase 2C pilot.",
    )
    slice_selector = slice_parser.add_mutually_exclusive_group(required=True)
    slice_selector.add_argument(
        "--recording-id",
        type=int,
        help="meeting_recordings.id to extract; must be provider_id 1026491.",
    )
    slice_selector.add_argument(
        "--provider-id",
        help="Provider media id to extract; Phase 2C is limited to 1026491.",
    )
    slice_parser.add_argument(
        "--start-seconds",
        type=int,
        default=0,
        help="Slice start offset in seconds.",
    )
    slice_parser.add_argument(
        "--duration-seconds",
        type=int,
        default=30,
        help="Slice duration in seconds.",
    )
    slice_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report the slice plan without running ffmpeg.",
    )
    slice_parser.add_argument("--json", action="store_true", help="Emit JSON result.")

    packet_parser = subparsers.add_parser(
        "create-early-read-packet",
        help="Create one local unpublished Early Read packet shell without media access.",
    )
    packet_selector = packet_parser.add_mutually_exclusive_group(required=True)
    packet_selector.add_argument("--recording-id", type=int, help="meeting_recordings.id")
    packet_selector.add_argument("--provider-id", help="Provider media id")
    packet_parser.add_argument(
        "--agenda-section",
        action="append",
        default=[],
        help="Agenda label to include; repeat for multiple labels.",
    )
    packet_parser.add_argument(
        "--slice",
        action="append",
        default=[],
        metavar="START-END",
        help="Selected seconds range, for example 0-30; repeat for multiple slices.",
    )
    packet_parser.add_argument("--transcript-path", help="Existing local transcript artifact path.")
    packet_parser.add_argument(
        "--backend",
        default="faster-whisper (planned/local)",
        help="Backend metadata to record in the shell.",
    )
    packet_parser.add_argument(
        "--model",
        default="tiny.en (planned; not invoked)",
        help="Model/configuration metadata to record in the shell.",
    )
    packet_parser.add_argument(
        "--human-review-status",
        default="awaiting human review",
        help="Human review status to record in the shell.",
    )
    packet_parser.add_argument("--artifact-root", default="artifacts")
    packet_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report the packet path without writing a file or requesting media.",
    )
    packet_parser.add_argument("--json", action="store_true", help="Emit JSON result.")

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
        elif args.command == "extract-audio-slice":
            result = extract_audio_slice(
                db,
                recording_id=args.recording_id,
                provider_id=args.provider_id,
                start_seconds=args.start_seconds,
                duration_seconds=args.duration_seconds,
                dry_run=args.dry_run,
            )
            print_audio_slice(result, as_json=args.json)
        elif args.command == "create-early-read-packet":
            result = create_early_read_packet(
                db,
                recording_id=args.recording_id,
                provider_id=args.provider_id,
                agenda_sections=args.agenda_section,
                slices=tuple(_parse_packet_slice(value) for value in args.slice),
                transcript_path=args.transcript_path,
                backend=args.backend,
                model=args.model,
                human_review_status=args.human_review_status,
                artifact_root=args.artifact_root,
                dry_run=args.dry_run,
            )
            print_early_read_packet(result, as_json=args.json)
    finally:
        db.close()


if __name__ == "__main__":
    main()
