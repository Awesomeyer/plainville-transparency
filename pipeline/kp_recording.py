"""Prepare a complete timestamped recording transcript for the local KP preview."""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import time
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import certifi
import requests

from api.automatic_summary import RecordingSource
from pipeline.codex_account import utc_now
from pipeline.kp_transcribe import CHUNK_SECONDS, DURATION_TOLERANCE, MAX_RECORDING_SECONDS
from pipeline.kp_videos import (
    _DATE_PATTERNS,
    TELVUE_PLAYER_BASE_URL,
    TELVUE_PROVIDER,
    MeetingVideo,
    _clean_title,
    _extract_telvue_playlist_item,
    _meeting_date_from_title,
    _telvue_media_id_from_playlist,
)
from pipeline.recording_pilot import _clock, _number
from pipeline.recordings import _telvue_caption_tracks
from pipeline.terra_runner import atomic_json

TOOLS = Path(__file__).resolve().parents[1] / "tmp" / "kp-transcription-tools"
ASR_MODEL = "small.en"
CAPTION_MODEL = "provider-captions"
PROVIDER_HOSTS = {"videoplayer.telvue.com", "telvuevod-secure.akamaized.net"}
REFERER = "https://videoplayer.telvue.com/"
WSL = ["wsl.exe", "-d", "Ubuntu", "--exec"]
# Acquisition has a 30-minute floor and two-hour ceiling. The local CPU worker
# allows twice the audio length plus 15 minutes, up to 8 hours 15 minutes.
ACQUISITION_TIMEOUT = 2 * 60 * 60
ASR_TIMEOUT_MARGIN = 15 * 60
CAPTION_MAX_GAP = 60
CAPTION_MAX_UNCOVERED = 0.20
MATERIAL_GAP_SECONDS = 30
_TIMESTAMP = r"(?:\d{2,}:[0-5]\d|[0-5]\d):[0-5]\d[.,]\d{3}"
_CUE = re.compile(rf"^({_TIMESTAMP})[ \t]+-->[ \t]+({_TIMESTAMP})(?:[ \t]+.*)?$")


class RecordingAssociationError(ValueError):
    """The advertised media cannot be associated with this meeting safely."""


def is_subcommittee_title(title):
    return bool(re.search(r"\bsub[\s-]*committee\b", title, re.IGNORECASE))


def is_kp_committee_title(title):
    return not is_subcommittee_title(title) and bool(
        re.search(r"\b(?:KP|King Philip(?: Regional)?) School Committee\b", title, re.IGNORECASE)
    )


def _title_key(title):
    return re.sub(r"[\W_]+", " ", _clean_title(title).casefold()).strip()


def _validate_listing(video):
    if (
        video.video_provider != TELVUE_PROVIDER
        or not video.provider_id.isdecimal()
        or video.source_url != f"{TELVUE_PLAYER_BASE_URL}/media/{video.provider_id}"
    ):
        raise RecordingAssociationError("Listing lacks a matching official KP TelVue player URL")


def _validate_player(video, playlist):
    _validate_listing(video)
    title = _clean_title(str(playlist.get("title") or ""))
    if (
        _telvue_media_id_from_playlist(playlist) != video.provider_id
        or not is_kp_committee_title(title)
        or _title_key(title) != _title_key(video.title)
    ):
        raise RecordingAssociationError("TelVue player ID or committee title differs from listing")
    try:
        # Multiple named dates are ambiguous even when the first happens to match.
        date = _meeting_date_from_title(title)
        date_count = sum(len(pattern.findall(title)) for pattern in _DATE_PATTERNS)
    except ValueError as exc:
        raise RecordingAssociationError("TelVue title contains an invalid meeting date") from exc
    if not date or date_count != 1 or date != video.meeting_date:
        raise RecordingAssociationError("TelVue title has no unique matching actual meeting date")


def _approved_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in PROVIDER_HOSTS:
        raise ValueError("TelVue advertised a URL outside the supported HTTPS media hosts")
    return url


def _fetch(url):
    response = requests.get(
        _approved_url(url),
        timeout=(10, 30),
        allow_redirects=False,
        headers={"User-Agent": "Mozilla/5.0", "Referer": REFERER},
    )
    response.raise_for_status()
    if response.status_code != 200:
        raise ValueError(f"Unexpected TelVue response status {response.status_code}")
    return response.content


def _caption_tracks(playlist):
    tracks = playlist.get("tracks")
    for track in tracks if isinstance(tracks, list) else []:
        matched = _telvue_caption_tracks({"tracks": [track]})
        if not matched or not matched[0].get("file"):
            continue
        language = track.get("srclang") or track.get("language") or track.get("lang")
        if language:
            english = re.fullmatch(r"en(?:[-_][\w-]+)?|eng|english", str(language), re.I)
        else:
            english = re.search(r"\benglish\b", str(matched[0].get("label", "")), re.I)
        if english:
            yield track, matched[0]["file"]


def _seconds(timestamp):
    *hours, minutes, seconds = timestamp.replace(",", ".").split(":")
    return (int(hours[0]) * 3600 if hours else 0) + int(minutes) * 60 + float(seconds)


def _parse_captions(data):
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n[ \t]*\n", text.strip())
    vtt = bool(re.match(r"^WEBVTT(?:[ \t]|\n|$)", blocks[0]))
    if vtt and "X-TIMESTAMP-MAP" in blocks.pop(0).upper():
        raise ValueError("Caption track uses a separate HLS timebase")
    segments = []
    for block in blocks:
        lines = block.splitlines()
        if vtt and lines and re.match(r"^(?:NOTE(?:[ \t]|$)|STYLE$|REGION$)", lines[0]):
            continue
        if not lines:
            continue
        timing_line = 0 if "-->" in lines[0] else 1
        if not vtt and (timing_line != 1 or not lines[0].strip().isdecimal()):
            raise ValueError("Caption track is neither WebVTT nor numbered SRT")
        if len(lines) <= timing_line + 1 or not (cue := _CUE.fullmatch(lines[timing_line])):
            raise ValueError("Caption track contains an invalid timed cue")
        body = lines[timing_line + 1 :]
        if any(_CUE.fullmatch(line) for line in body):
            raise ValueError("Caption track contains improperly separated cues")
        caption = unescape(re.sub(r"<[^>]*>", "", " ".join(body))).strip()
        segments.append({"start": _seconds(cue[1]), "end": _seconds(cue[2]), "text": caption})
    return segments


def _validate_segments(rows, duration):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Transcript contains no timestamped speech")
    start_cursor = end_cursor = 0.0
    gaps = []
    prompt = []
    for row in rows:
        start, end, caption = _number(row["start"]), _number(row["end"]), row["text"]
        if (
            not start_cursor <= start < end <= duration + 0.001
            or not isinstance(caption, str)
            or not caption.strip()
        ):
            raise ValueError("Transcript contains empty, out-of-bounds or unordered segments")
        if start > end_cursor:
            gaps.append([end_cursor, start])
        start_cursor = start
        end_cursor = max(end, end_cursor)
        prompt.append([_clock(start), _clock(end), caption])
    if duration > end_cursor:
        gaps.append([end_cursor, duration])
    return prompt, gaps


def _material_gap_summary(gaps, model):
    intervals = [
        f"{_clock(start)} to {_clock(end)}"
        for start, end in gaps
        if end - start >= MATERIAL_GAP_SECONDS
    ]
    if not intervals:
        return []
    label = "No provider captions" if model == CAPTION_MODEL else "No transcribed speech"
    return [f"{label} in these intervals of at least 30 seconds: {', '.join(intervals)}."]


def _validate_audio(transcript, advertised):
    duration = _number(transcript["audio_seconds"])
    if not math.isclose(duration, advertised, abs_tol=DURATION_TOLERANCE):
        raise ValueError(f"Decoded audio ({duration:.2f}s) differs from TelVue ({advertised:g}s)")
    cursor, position = 0.0, 0
    rows = transcript["segments"]
    chunks = transcript["chunks"]
    for index, chunk in enumerate(chunks):
        seconds = _number(chunk["duration"])
        count = chunk["segments"]
        if (
            chunk["chunk"] != f"chunk-{index:03d}.flac"
            or not math.isclose(_number(chunk["offset"]), cursor, abs_tol=0.001)
            or not 0 < seconds <= CHUNK_SECONDS + 0.10
            or (index < len(chunks) - 1 and seconds < CHUNK_SECONDS - 0.10)
            or type(count) is not int
            or count < 0
        ):
            raise ValueError("Decoded chunks are out of order or incomplete")
        end = cursor + seconds
        for row in rows[position : position + count]:
            if not cursor - 0.001 <= _number(row["start"]) < end or _number(row["end"]) > end + 2:
                raise ValueError("Transcript segment falls outside its audio chunk")
        cursor, position = end, position + count
    if not math.isclose(cursor, duration, abs_tol=0.001) or position != len(rows):
        raise ValueError("Decoded coverage or segment totals disagree with transcript")
    return duration


def _ffmpeg():
    if configured := os.environ.get("KP_FFMPEG"):
        return configured
    bundled = sorted((TOOLS / "packages" / "imageio_ffmpeg" / "binaries").glob("ffmpeg-*.exe"))
    if not bundled:
        raise ValueError("Installed KP FFmpeg is missing. Set KP_FFMPEG to its executable path.")
    return str(bundled[0])


def _wsl_path(path):
    try:
        return subprocess.run(
            [*WSL, "wslpath", "-a", path.resolve().as_posix()],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(
            f"Ubuntu WSL cannot access {path.name}. Check the installed distro."
        ) from exc


def _command(command, timeout, log_path, *, cwd=None):
    try:
        with log_path.open("wb") as log:
            subprocess.run(
                command, check=True, timeout=timeout, cwd=cwd, stdout=log, stderr=subprocess.STDOUT
            )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"{log_path.stem} failed. Inspect {log_path.name}: {exc}") from exc


def _media_url(playlist):
    sources = playlist.get("sources") or []
    candidates = [entry.get("file") for entry in sources if isinstance(entry, dict)]
    candidates.append(playlist.get("file"))
    offered = [item for item in candidates if isinstance(item, str) and item]
    hls = next((item for item in offered if urlsplit(item).path.endswith(".m3u8")), None)
    if not offered:
        raise ValueError("TelVue player did not advertise downloadable media")
    return _approved_url(urljoin(REFERER, hls or offered[0]))


def _transcribe(playlist, run_dir, advertised, timings):
    url = _media_url(playlist)
    python = TOOLS / "linux-python312" / "bin" / "python"
    models = TOOLS / "models" / "models--Systran--faster-whisper-small.en" / "snapshots"
    available = sorted(models.glob("*/model.bin"))
    if not python.exists() or not available:
        raise ValueError("Installed Ubuntu WSL Python or local small.en model is missing")
    media = run_dir / "media"
    result = run_dir / "asr-decoded.json"
    media.mkdir()
    start = time.monotonic()
    try:
        _command(
            [
                _ffmpeg(),
                "-hide_banner",
                "-loglevel",
                "warning",
                "-nostdin",
                "-xerror",
                "-rw_timeout",
                "30000000",
                "-protocol_whitelist",
                "https,tls,tcp,crypto",
                "-tls_verify",
                "1",
                "-ca_file",
                certifi.where(),
                "-headers",
                f"Referer: {REFERER}\r\nUser-Agent: Mozilla/5.0\r\n",
                "-i",
                url,
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-t",
                str(MAX_RECORDING_SECONDS + 2),
                "-c:a",
                "flac",
                "-f",
                "segment",
                "-segment_time",
                str(CHUNK_SECONDS),
                "-reset_timestamps",
                "1",
                "-segment_list",
                "chunks.csv",
                "chunk-%03d.flac",
            ],
            min(ACQUISITION_TIMEOUT, max(1800, int(advertised))),
            run_dir / "ffmpeg.log",
            cwd=media,
        )
    finally:
        timings["audio_acquisition_seconds"] = round(time.monotonic() - start, 2)
    start = time.monotonic()
    try:
        ceiling = math.ceil(2 * advertised + ASR_TIMEOUT_MARGIN)
        _command(
            [
                *WSL,
                "timeout",
                "--kill-after=10s",
                str(ceiling),
                _wsl_path(python),
                _wsl_path(Path(__file__).with_name("kp_transcribe.py")),
                _wsl_path(media),
                _wsl_path(result),
                str(advertised),
                _wsl_path(available[0].parent),
            ],
            ceiling + 30,
            run_dir / "transcription.log",
        )
        return json.loads(result.read_text(encoding="utf-8"))
    finally:
        timings["transcription_seconds"] = round(time.monotonic() - start, 2)


def prepare_recording(video, output, run_dir, *, fetch=_fetch, transcribe=_transcribe):
    """Verify the player against discovery, then save full captions or decoded-audio ASR."""
    output, run_dir = Path(output).resolve(), Path(run_dir).resolve()
    if not run_dir.is_relative_to(output / "runs"):
        raise ValueError("Recording run directory must be within the preview's runs directory")
    _validate_listing(video)
    playlist = _extract_telvue_playlist_item(fetch(video.source_url).decode("utf-8"))
    _validate_player(video, playlist)
    run_dir.mkdir(parents=True, exist_ok=True)
    metadata = {
        "page_url": video.source_url,
        "playlist": playlist,
        "retrieved_at": utc_now(),
        "meeting_date": video.meeting_date,
        "caption_attempts": [],
        "timings": {},
    }
    try:
        advertised = _number(playlist.get("duration"))
        if not 0 < advertised <= MAX_RECORDING_SECONDS:
            raise ValueError(
                "TelVue recording is outside the supported duration of up to four hours"
            )
        for index, (track, location) in enumerate(_caption_tracks(playlist)):
            attempt = {"track": track, "saved_path": f"captions-{index}.original"}
            metadata["caption_attempts"].append(attempt)
            try:
                raw = fetch(_approved_url(urljoin(video.source_url, location)))
                (run_dir / attempt["saved_path"]).write_bytes(raw)
                rows = _parse_captions(raw)
                prompt, gaps = _validate_segments(rows, advertised)
                missing = [end - start for start, end in gaps]
                if max(missing, default=0) > CAPTION_MAX_GAP or sum(missing) > (
                    advertised * CAPTION_MAX_UNCOVERED
                ):
                    raise ValueError("Captions have substantial uncovered intervals")
            except (OSError, ValueError, requests.RequestException) as exc:
                attempt["failure"] = str(exc)
            else:
                attempt["accepted"] = True
                transcript = {"segments": rows}
                duration, model = advertised, CAPTION_MODEL
                coverage = [
                    f"Provider captions run from {prompt[0][0]} through {prompt[-1][1]} "
                    f"of the {_clock(duration)} recording."
                ]
                break
        else:
            transcript = transcribe(playlist, run_dir, advertised, metadata["timings"])
            duration, model = _validate_audio(transcript, advertised), ASR_MODEL
            prompt, gaps = _validate_segments(transcript["segments"], duration)
            coverage = [
                f"Audio from the start through {_clock(duration)} was processed. The speech "
                f"transcript runs from {prompt[0][0]} through {prompt[-1][1]}.",
                "Machine transcription may mishear names, numbers and overlapping speech.",
            ]
        metadata["decoded_audio_seconds"] = duration if model == ASR_MODEL else None
        transcript.update(
            complete=True, source=video.source_url, model=model, coverage_gaps_seconds=gaps
        )
        path = run_dir / "transcript.json"
        atomic_json(path, transcript)
        source = RecordingSource(
            title=video.title,
            url=video.source_url,
            meeting_date=video.meeting_date,
            transcript_path=path.relative_to(output).as_posix(),
            audio_seconds=float(duration),
            transcript_model=model,
            segment_count=len(prompt),
        )
        return source, prompt, coverage + _material_gap_summary(gaps, model)
    finally:
        atomic_json(run_dir / "source.json", metadata)


def _saved_json(path, output):
    artifacts = [path, *(parent for parent in path.parents if parent.is_relative_to(output))]
    if (
        not path.resolve().is_relative_to(output)
        or path.stat().st_nlink != 1
        or any(item.is_symlink() or item.is_junction() for item in artifacts)
    ):
        raise ValueError("Saved recording artifact is linked or outside the preview")
    return json.loads(path.read_text(encoding="utf-8"))


def load_recording(output, source):
    """Validate and reuse a published Phase 2 or Phase 3 transcript with new documents."""
    output = Path(output).resolve()
    relative = Path(source.transcript_path)
    if (
        relative.is_absolute()
        or relative.parts[:1] != ("runs",)
        or ".." in relative.parts
        or relative.name != "transcript.json"
    ):
        raise ValueError("Recording transcript must be saved below the preview's runs directory")
    path = output / relative
    transcript = _saved_json(path, output)
    metadata = _saved_json(path.with_name("source.json"), output)
    if (
        transcript.get("complete") is not True
        or transcript.get("source") != source.url
        or metadata.get("page_url") != source.url
        or metadata.get("meeting_date", source.meeting_date) != source.meeting_date
        or transcript.get("model") != source.transcript_model
        or source.transcript_model not in {ASR_MODEL, CAPTION_MODEL}
    ):
        raise ValueError("Saved recording is incomplete or differs from its published source")
    playlist = metadata["playlist"]
    video = MeetingVideo(
        source.title,
        source.url.rsplit("/", 1)[-1],
        source.url,
        source.meeting_date,
        video_provider=TELVUE_PROVIDER,
    )
    _validate_player(video, playlist)
    advertised = _number(playlist.get("duration"))
    if not 0 < advertised <= MAX_RECORDING_SECONDS or not math.isclose(
        advertised, source.audio_seconds, abs_tol=DURATION_TOLERANCE
    ):
        raise ValueError("Saved recording duration differs from its published source")
    if source.transcript_model == ASR_MODEL:
        # The Phase 2 transcript kept decoded duration in its snapshot, not the transcript JSON.
        if (
            _validate_audio({"audio_seconds": source.audio_seconds, **transcript}, advertised)
            != source.audio_seconds
        ):
            raise ValueError("Saved decoded audio duration differs from its published source")
    prompt, _ = _validate_segments(transcript["segments"], source.audio_seconds)
    if len(prompt) != source.segment_count:
        raise ValueError("Saved recording segment count differs from its published source")
    return source, prompt
