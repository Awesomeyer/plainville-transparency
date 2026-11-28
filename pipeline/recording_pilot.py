"""Update the October 19 King Philip local preview from its saved full recording transcript."""

from __future__ import annotations

import argparse
import json
import math
import uuid
from pathlib import Path

from api.automatic_summary import RecordingSource, load_snapshot, preview_location
from pipeline.codex_account import utc_now
from pipeline.terra_runner import atomic_json, run_document_job_locked, single_writer

BODY = "King Philip School Committee"
MEETING_DATE = "2026-10-19"
SOURCE_URL = "https://videoplayer.telvue.com/player/LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui/media/1052669"
SOURCE_TITLE = "KP School Committee Meeting - October 19th, 2026"
SOURCE_DURATION = 8139
PACKET_URL = (
    "https://www.kingphilip.org/wp-content/uploads/2026/10/School-Committee-Meeting-101926.pdf"
)


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("recording timeline requires finite nonnegative numbers")
    return value


def _clock(seconds):
    minutes, second = divmod(int(seconds), 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour:02d}:{minute:02d}:{second:02d}"


def _validate_recording(transcript, source, audio, verification, audio_directory):
    playlist = source["playlist"]
    if (
        source["page_url"] != SOURCE_URL
        or transcript["source"] != SOURCE_URL
        or verification["source_url"] != SOURCE_URL
        or playlist["mediaid"] != "medium/1052669"
        or playlist["title"] != SOURCE_TITLE
    ):
        raise ValueError("source does not match the official October 19 King Philip recording")
    if playlist["tracks"] != [] or transcript["model"] != "small.en":
        raise ValueError("pilot requires the saved fallback transcript for the captionless source")
    if (
        transcript["complete"] is not True
        or verification["complete"] is not True
        or verification["model"] != transcript["model"]
    ):
        raise ValueError("saved transcript is incomplete")
    audio_chunks = audio["chunks"]
    transcript_chunks = transcript["chunks"]
    if not len(audio_chunks) == len(transcript_chunks) == verification["audio_chunks"]:
        raise ValueError("audio, transcript and verification chunk counts differ")

    total = 0
    boundaries = []
    chunks = zip(audio_chunks, transcript_chunks, strict=True)
    for index, (recorded, transcribed) in enumerate(chunks):
        name = f"chunk-{index:03d}.flac"
        path = audio_directory / name
        if (
            recorded["chunk"] != name
            or transcribed["chunk"] != name
            or not path.is_file()
            or path.stat().st_size == 0
        ):
            raise ValueError(f"saved audio chunk {name} is missing or misidentified")
        duration = _number(recorded["duration"])
        if (
            duration <= 0
            or not math.isclose(_number(transcribed["offset"]), total, abs_tol=0.001)
            or not math.isclose(_number(transcribed["duration"]), duration, abs_tol=0.001)
        ):
            raise ValueError(f"audio timeline has a gap or mismatched duration at {name}")
        count = transcribed["segments"]
        if type(count) is not int or count < 0:
            raise ValueError(f"invalid transcript segment count at {name}")
        boundaries.append((total, total + duration, count))
        total += duration

    provider_duration = _number(playlist["duration"])
    if (
        provider_duration != SOURCE_DURATION
        or abs(total - provider_duration) > 0.5
        or audio["source_seconds"] != provider_duration
        or verification["source_seconds_rounded"] != provider_duration
        or not math.isclose(_number(audio["total_seconds"]), total, abs_tol=0.001)
        or not math.isclose(_number(verification["audio_seconds"]), total, abs_tol=0.001)
    ):
        raise ValueError("processed audio does not cover the saved official recording duration")
    segments = transcript["segments"]
    segment_count = sum(count for _, _, count in boundaries)
    if not segments or not len(segments) == segment_count == verification["transcript_segments"]:
        raise ValueError("transcript segments are empty or incomplete")
    prompt_segments = []
    previous_start = previous_end = 0
    index = 0
    for chunk_start, chunk_end, count in boundaries:
        for segment in segments[index : index + count]:
            start, end = _number(segment["start"]), _number(segment["end"])
            text = segment["text"]
            if (
                not previous_start <= start < end <= total
                or end < previous_end
                or not isinstance(text, str)
                or not text.strip()
            ):
                raise ValueError("transcript contains an invalid or out-of-order segment")
            # This ASR output has up to 1.484 seconds of trailing overlap at chunk boundaries.
            if not chunk_start - 0.001 <= start < chunk_end or end > chunk_end + 2:
                raise ValueError("transcript segment falls outside its audio chunk")
            previous_start, previous_end = start, end
            prompt_segments.append([_clock(start), _clock(end), text])
        index += count
    first = segments[0]["start"]
    verified_end = _number(verification["last_timestamp"])
    if not math.isclose(
        _number(verification["first_timestamp"]), first, abs_tol=0.001
    ) or not math.isclose(verified_end, previous_end, abs_tol=0.001):
        raise ValueError("transcript speech boundaries differ from the saved verification")
    return total, prompt_segments


def run_pilot(
    directory,
    meeting_id,
    *,
    transcript_path,
    source_metadata,
    audio_validation,
    verification,
    audio_directory,
    **runner_options,
):
    directory = preview_location(directory)
    with single_writer(directory):
        run_dir = preview_location(directory / "runs" / uuid.uuid4().hex)
        run_dir.mkdir(parents=True)
        started_at = utc_now()
        try:
            prior = load_snapshot(directory, meeting_id)
            if (
                prior.body != BODY
                or prior.meeting_date != MEETING_DATE
                or not any(
                    item.url == PACKET_URL and item.kind in {"agenda", "packet"}
                    for item in prior.document_sources
                )
            ):
                raise ValueError("select the October 19 King Philip page with its official packet")
            if prior.recording_source:
                raise ValueError("this pilot recording already has coverage")
            saved_inputs = {
                "transcript.json": transcript_path,
                "source.json": source_metadata,
                "audio-validation.json": audio_validation,
                "verification.json": verification,
            }
            original = {name: Path(path).read_bytes() for name, path in saved_inputs.items()}
            total, segments = _validate_recording(
                *(json.loads(data) for data in original.values()), Path(audio_directory)
            )
            for name, data in original.items():
                (run_dir / name).write_bytes(data)
            atomic_json(run_dir / "previous-snapshot.json", prior.model_dump())
            source = RecordingSource(
                title=SOURCE_TITLE,
                url=SOURCE_URL,
                meeting_date=MEETING_DATE,
                transcript_path=(run_dir / "transcript.json").relative_to(directory).as_posix(),
                audio_seconds=total,
                transcript_model="small.en",
                segment_count=len(segments),
            )
        except (KeyError, OSError, TypeError, ValueError) as exc:
            metrics = {
                "status": "failed",
                "stage": "recording_input",
                "started_at": started_at,
                "finished_at": utc_now(),
                "reason": f"{type(exc).__name__}: {exc}",
            }
            atomic_json(run_dir / "metrics.json", metrics)
            return {"metrics": metrics, "run_directory": str(run_dir)}
        gaps = list(prior.coverage_gaps)
        gaps.extend(
            [
                f"Audio from the start through {_clock(total)} was processed. "
                f"The speech transcript runs from {segments[0][0]} through {segments[-1][1]}.",
                "Machine transcription may mishear names, numbers and overlapping speech.",
            ]
        )
        meeting = {"meeting_id": meeting_id, "body": prior.body, "meeting_date": prior.meeting_date}
        return run_document_job_locked(
            meeting,
            prior.document_sources,
            [],
            gaps,
            directory,
            run_dir,
            recording=(source, segments),
            **runner_options,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--meeting-id", required=True, type=int)
    parser.add_argument("--transcript", dest="transcript_path", required=True, type=Path)
    parser.add_argument("--source-metadata", required=True, type=Path)
    parser.add_argument("--audio-validation", required=True, type=Path)
    parser.add_argument("--verification", required=True, type=Path)
    parser.add_argument("--audio-directory", required=True, type=Path)
    try:
        result = run_pilot(**vars(parser.parse_args()))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Local recording pilot failed: {exc}\n")
    print(json.dumps(result, indent=2, ensure_ascii=True))
    if result["metrics"]["status"] != "published_locally":
        parser.exit(2)


if __name__ == "__main__":
    main()
