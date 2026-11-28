"""Private, sampled KP video Early Reads for the owner's email digest."""

from __future__ import annotations

import html
import json
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import imageio_ffmpeg
import requests

from pipeline.kp_videos import _extract_telvue_playlist_item
from pipeline.recordings import TELVUE_FFMPEG_HEADERS, _select_lowest_bandwidth_variant

logger = logging.getLogger(__name__)

KP_BODY_SLUG = "King Philip School Committee"
TELVUE_PROVIDER = "telvue"
SAMPLE_SECONDS = 120
SAMPLE_FRACTIONS = (0.12, 0.28, 0.44, 0.60, 0.76, 0.90)


@dataclass(frozen=True)
class EarlyReadResult:
    markdown: str
    html: str
    markdown_path: str
    html_path: str
    sample_count: int
    reused: bool = False


def _artifact_dir(video: dict, artifact_root: str | Path) -> Path:
    meeting_date = video.get("meeting_date") or "date-unknown"
    provider_id = str(video["provider_id"])
    return (
        Path(artifact_root)
        / "recordings"
        / "king-philip-school-committee"
        / str(meeting_date)
        / provider_id
    )


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def _signal_label(text: str) -> str:
    lowered = text.lower()
    if any(term in lowered for term in ("motion", "second", "all in favor", "vote")):
        return "Possible action or vote"
    if any(term in lowered for term in ("budget", "finance", "fee", "cost", "fund")):
        return "Budget or finance discussion"
    if any(term in lowered for term in ("policy", "handbook", "regulation")):
        return "Policy or handbook discussion"
    if "public comment" in lowered:
        return "Public comment"
    return "Meeting discussion"


def _excerpt(text: str, limit: int = 500) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1].rstrip() + "…"


def _markdown_cell(value: str) -> str:
    return value.replace("|", "\\|")


def _confidence_in_notes(transcript: str, agenda_label: str) -> str:
    if not transcript.strip() or agenda_label == "Possible action or vote":
        return "Low"
    return "Medium"


def _sample_text(sample: dict[str, object], *keys: str) -> str:
    """Return the first populated human-written field from a sample."""
    for key in keys:
        value = sample.get(key)
        if value:
            return str(value)
    return ""


def _observation_inference(transcript: str, agenda_label: str) -> str:
    """Create the concise, qualified note used by the Early Read Packet Shell."""
    if not transcript.strip():
        return "No reliable speech was transcribed in this sample."

    if agenda_label == "Possible action or vote":
        return (
            "The sample appears to include motion or vote language. Exact motion wording, "
            "disposition, and vote count should be checked against the meeting materials."
        )
    if agenda_label == "Budget or finance discussion":
        return (
            "The sample appears to discuss budget or finance matters. Amounts, decisions, "
            "and attributed speakers should be checked against the meeting materials."
        )
    if agenda_label == "Policy or handbook discussion":
        return (
            "The sample appears to discuss policy or handbook matters. Exact proposed "
            "language and decisions should be checked against the meeting materials."
        )
    if agenda_label == "Public comment":
        return (
            "The sample appears to include public comment. Speaker identities and exact "
            "statements should be checked against the meeting materials."
        )
    return (
        "The sample contains meeting discussion, but the automatic sample does not identify "
        "a more specific agenda signal. Use the meeting materials for exact context."
    )


def _notes(sample: dict[str, object], agenda_label: str) -> str:
    """Use the packet-shell observation when present, otherwise infer one from the sample."""
    observation = _sample_text(
        sample,
        "observation_inference",
        "observation",
        "notes",
    )
    if observation:
        return _excerpt(observation)
    return _observation_inference(str(sample.get("transcript", "")), agenda_label)


def _note_confidence(sample: dict[str, object], transcript: str, agenda_label: str) -> str:
    return _sample_text(sample, "confidence_in_notes", "confidence") or _confidence_in_notes(
        transcript, agenda_label
    )


def _render(video: dict, samples: list[dict]) -> tuple[str, str]:
    title = str(video.get("title") or "KP School Committee meeting")
    source_url = str(video.get("source_url") or "")
    date = str(video.get("meeting_date") or "date unknown")
    markdown_lines = [
        "## Recording provenance",
        "",
        f"- Body: {KP_BODY_SLUG}",
        f"- Meeting date: {date}",
        f"- Title: {title}",
        f"- Source: {source_url}",
        "",
        "| Timestamp | Agenda label | Notes | Confidence in notes |",
        "| --- | --- | --- | --- |",
    ]
    html_parts = [
        '<div class="early-read">',
        "<h3>Recording provenance</h3>",
        "<ul>",
        f"<li><strong>Body:</strong> {html.escape(KP_BODY_SLUG)}</li>",
        f"<li><strong>Meeting date:</strong> {html.escape(date)}</li>",
        f"<li><strong>Title:</strong> {html.escape(title)}</li>",
        (
            "<li><strong>Source:</strong> "
            f'<a href="{html.escape(source_url)}">{html.escape(source_url)}</a></li>'
        ),
        "</ul>",
        '<table border="1" cellpadding="6" cellspacing="0">',
        (
            "<thead><tr><th>Timestamp</th><th>Agenda label</th><th>Notes</th>"
            "<th>Confidence in notes</th></tr></thead><tbody>"
        ),
    ]
    for sample in samples:
        time_range = f"{_clock(sample['start_seconds'])}–{_clock(sample['end_seconds'])}"
        label = _signal_label(sample["transcript"])
        notes = _notes(sample, label)
        confidence = _note_confidence(sample, sample["transcript"], label)
        markdown_lines.append(
            "| "
            + " | ".join(_markdown_cell(value) for value in (time_range, label, notes, confidence))
            + " |"
        )
        html_parts.append(
            "<tr>"
            f"<td>{html.escape(time_range)}</td>"
            f"<td>{html.escape(label)}</td>"
            f"<td>{html.escape(notes)}</td>"
            f"<td>{html.escape(confidence)}</td>"
            "</tr>"
        )
    html_parts.extend(["</tbody></table>", "</div>"])
    return "\n".join(markdown_lines).rstrip() + "\n", "\n".join(html_parts)


def generate_kp_video_early_read(
    video: dict,
    *,
    artifact_root: str | Path = "artifacts",
    timeout: int = 30,
    session: requests.Session | None = None,
    ffmpeg_exe: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    model_factory: Callable[..., object] | None = None,
) -> EarlyReadResult | None:
    """Generate and cache a bounded private Early Read for one new KP TelVue video."""
    if video.get("body_slug") != KP_BODY_SLUG or video.get("video_provider") != TELVUE_PROVIDER:
        return None

    artifact_dir = _artifact_dir(video, artifact_root)
    markdown_path = artifact_dir / "digest-early-read.md"
    html_path = artifact_dir / "digest-early-read.html"
    if markdown_path.exists() and html_path.exists():
        return EarlyReadResult(
            markdown=markdown_path.read_text(encoding="utf-8"),
            html=html_path.read_text(encoding="utf-8"),
            markdown_path=str(markdown_path),
            html_path=str(html_path),
            sample_count=len(SAMPLE_FRACTIONS),
            reused=True,
        )

    client = session or requests.Session()
    page_response = client.get(str(video["source_url"]), timeout=timeout)
    page_response.raise_for_status()
    playlist_item = _extract_telvue_playlist_item(page_response.text)
    if not playlist_item:
        raise ValueError("TelVue playlist metadata was not found")
    media_url = str(playlist_item.get("file") or "")
    duration_seconds = int(playlist_item.get("duration") or 0)
    if not media_url or duration_seconds <= SAMPLE_SECONDS:
        raise ValueError("TelVue metadata did not provide a usable media URL and duration")

    manifest_response = client.get(media_url, timeout=timeout)
    manifest_response.raise_for_status()
    variant_url = _select_lowest_bandwidth_variant(manifest_response.text, media_url)
    starts = tuple(
        min(int(duration_seconds * fraction), duration_seconds - SAMPLE_SECONDS)
        for fraction in SAMPLE_FRACTIONS
    )

    artifact_dir.mkdir(parents=True, exist_ok=True)
    segments_dir = artifact_dir / "segments"
    segments_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / "source.json").write_text(
        json.dumps(
            {
                "generated_at": datetime.now(UTC).isoformat(),
                "body_slug": video["body_slug"],
                "meeting_date": video.get("meeting_date"),
                "title": video.get("title"),
                "provider": video["video_provider"],
                "provider_id": video["provider_id"],
                "page_url": video["source_url"],
                "duration_seconds": duration_seconds,
                "sample_seconds": SAMPLE_SECONDS,
                "sample_starts": starts,
                "full_meeting_downloaded": False,
                "full_meeting_transcribed": False,
                "publication_scope": "private email digest only",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (artifact_dir / "media.master.m3u8").write_text(manifest_response.text, encoding="utf-8")

    if model_factory is None:
        from faster_whisper import WhisperModel

        model_factory = WhisperModel
    model = model_factory("tiny.en", device="cpu", compute_type="int8", local_files_only=True)
    ffmpeg_path = ffmpeg_exe or imageio_ffmpeg.get_ffmpeg_exe()
    samples: list[dict] = []
    for start in starts:
        end = start + SAMPLE_SECONDS
        wav_path = segments_dir / f"{start:04d}-{end:04d}.wav"
        transcript_path = segments_dir / f"{start:04d}-{end:04d}-tiny-en.json"
        if transcript_path.exists():
            sample = json.loads(transcript_path.read_text(encoding="utf-8"))
            samples.append(sample)
            continue
        if not wav_path.exists():
            runner(
                [
                    ffmpeg_path,
                    "-hide_banner",
                    "-y",
                    "-ss",
                    str(start),
                    "-t",
                    str(SAMPLE_SECONDS),
                    "-headers",
                    TELVUE_FFMPEG_HEADERS,
                    "-i",
                    variant_url,
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-acodec",
                    "pcm_s16le",
                    str(wav_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
        segments, info = model.transcribe(
            str(wav_path),
            language="en",
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        segment_rows = [
            {"start": round(item.start, 2), "end": round(item.end, 2), "text": item.text.strip()}
            for item in segments
        ]
        sample = {
            "start_seconds": start,
            "end_seconds": end,
            "backend": "faster-whisper",
            "model": "tiny.en",
            "language": getattr(info, "language", "en"),
            "transcript": " ".join(row["text"] for row in segment_rows).strip(),
            "segments": segment_rows,
            "full_meeting_transcribed": False,
            "published_publicly": False,
        }
        transcript_path.write_text(json.dumps(sample, indent=2) + "\n", encoding="utf-8")
        samples.append(sample)

    markdown_text, html_text = _render(video, samples)
    markdown_path.write_text(markdown_text, encoding="utf-8")
    html_path.write_text(html_text, encoding="utf-8")
    logger.info("Generated private KP Early Read with %d samples: %s", len(samples), markdown_path)
    return EarlyReadResult(
        markdown=markdown_text,
        html=html_text,
        markdown_path=str(markdown_path),
        html_path=str(html_path),
        sample_count=len(samples),
    )
