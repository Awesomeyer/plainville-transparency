"""Transcribe downloaded audio with the installed Ubuntu WSL model."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

CHUNK_SECONDS = 600
MAX_RECORDING_SECONDS = 4 * 60 * 60
# TelVue advertises whole seconds. FLAC framing contributes a small extra fraction.
DURATION_TOLERANCE = 1.0


def _decoded_seconds(path):
    import av

    samples = 0
    with av.open(str(path)) as container:
        for frame in container.decode(audio=0):
            if frame.sample_rate != 16000 or len(frame.layout.channels) != 1:
                raise ValueError(f"Expected mono 16 kHz audio in {path.name}")
            if frame.time is None or not math.isclose(frame.time, samples / 16000, abs_tol=0.002):
                raise ValueError(f"Decoded audio has a timestamp gap in {path.name}")
            samples += frame.samples
    return samples / 16000


def _audio_chunks(media, source_seconds):
    with (media / "chunks.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    files = sorted(media.glob("chunk-*.flac"))
    if not rows or len(rows) != len(files):
        raise ValueError("Missing audio chunks or incomplete FFmpeg segment list")

    cursor = 0.0
    chunks = []
    for index, (file, (name, first, last)) in enumerate(zip(files, rows, strict=True)):
        if name != file.name or name != f"chunk-{index:03d}.flac":
            raise ValueError("Audio chunks are missing or out of order")
        start, end = float(first), float(last)
        duration = _decoded_seconds(file)
        if (
            not math.isclose(start, cursor, abs_tol=0.10)
            or not math.isclose(end, cursor + duration, abs_tol=0.10)
            or not 0 < duration <= CHUNK_SECONDS + 0.10
            or (index < len(files) - 1 and duration < CHUNK_SECONDS - 0.10)
        ):
            raise ValueError(f"Noncontiguous or incomplete audio at {name}")
        chunks.append({"chunk": name, "offset": cursor, "duration": duration})
        cursor += duration
    if not math.isclose(cursor, source_seconds, abs_tol=DURATION_TOLERANCE):
        raise ValueError(f"Decoded {cursor:.2f}s of the advertised {source_seconds:g}s")
    return chunks, cursor


def transcribe(media, output, source_seconds, model_directory):
    from faster_whisper import WhisperModel

    if not 0 < source_seconds <= MAX_RECORDING_SECONDS:
        raise ValueError("Recording exceeds the supported four-hour duration")
    if not (model_directory / "model.bin").is_file():
        raise ValueError("Installed faster-whisper small.en model is missing")
    chunks, total = _audio_chunks(media, source_seconds)
    model = WhisperModel(
        str(model_directory),
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
        local_files_only=True,
    )
    rows = []
    for chunk in chunks:
        segments, _ = model.transcribe(
            str(media / chunk["chunk"]),
            language="en",
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt="King Philip Regional School District. School Committee. "
            "Wrentham, Norfolk, Plainville.",
        )
        offset = chunk["offset"]
        recognized = [
            {
                "start": offset + segment.start,
                "end": offset + segment.end,
                "text": segment.text.strip(),
            }
            for segment in segments
            if segment.text.strip()
        ]
        chunk["segments"] = len(recognized)
        rows.extend(recognized)
    output.write_text(
        json.dumps(
            {
                "audio_seconds": total,
                "chunks": chunks,
                "segments": rows,
            },
            allow_nan=False,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("source_seconds", type=float)
    parser.add_argument("model_directory", type=Path)
    transcribe(**vars(parser.parse_args()))
