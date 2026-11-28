"""Generate → publish to a local snapshot using saved source/response files only."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from api.automatic_summary import (
    BASE,
    Snapshot,
    canonical,
    load_snapshot,
    preview_location,
    render_snapshot,
)


class SavedResponseClient:
    """Local adapter for the existing summarizer; has no network or API client."""

    def __init__(self, response):
        self.response = response
        self.models = self

    def generate_content(self, **kwargs):
        return SimpleNamespace(
            text=self.response,
            usage_metadata=SimpleNamespace(prompt_token_count=None, candidates_token_count=None),
        )


def publish(
    directory,
    *,
    meeting_id,
    body,
    meeting_date,
    source_kind,
    source_title,
    source_url,
    source_note,
    source_path,
    saved_response_path,
    now=None,
):
    """Publish the summarizer's entire result; no review/verification stage or claim filter."""
    from pipeline.terra_runner import single_writer

    directory = preview_location(directory)
    if type(meeting_id) is not int or meeting_id <= 0:
        raise ValueError("meeting ID must be a positive integer")
    directory.mkdir(parents=True, exist_ok=True)
    with single_writer(directory):
        if (directory / "pilot.json").exists():
            raise ValueError("Use a separate preview directory for saved-response jobs")
        return _publish_locked(
            directory,
            meeting_id=meeting_id,
            body=body,
            meeting_date=meeting_date,
            source_kind=source_kind,
            source_title=source_title,
            source_url=source_url,
            source_note=source_note,
            source_path=source_path,
            saved_response_path=saved_response_path,
            now=now,
        )


def _publish_locked(
    directory,
    *,
    meeting_id,
    body,
    meeting_date,
    source_kind,
    source_title,
    source_url,
    source_note,
    source_path,
    saved_response_path,
    now,
):
    source_path = Path(source_path)
    source_bytes = source_path.read_bytes()
    response = Path(saved_response_path).read_text(encoding="utf-8")
    identity = hashlib.sha256(
        canonical(
            {
                "meeting_id": meeting_id,
                "body": body,
                "meeting_date": meeting_date,
                "kind": source_kind,
                "title": source_title,
                "url": source_url,
                "note": source_note,
                "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
                "saved_response": response,
            }
        ).encode()
    ).hexdigest()
    target = directory / f"meeting-{meeting_id}.json"
    if target.exists():
        prior = load_snapshot(directory, meeting_id)
        if prior.body != body or prior.meeting_date != meeting_date:
            raise ValueError("meeting ID already belongs to another body/date")
        if prior.input_identity == identity:
            return prior

    # Import only on the preparation side. HTTP reads never import pipeline code.
    from pipeline.summarize import summarize_document

    if source_path.suffix.lower() == ".pdf":
        content, media = source_bytes, "application/pdf"
    else:
        content, media = source_bytes.decode("utf-8"), "text/plain"
    result = summarize_document(
        SavedResponseClient(response),
        {
            "body_slug": body,
            "meeting_date": meeting_date,
            "doc_type": source_kind,
            "title": source_title,
        },
        content,
        media,
    )
    instant = now or datetime.now(UTC).isoformat()
    snapshot = Snapshot(
        format="automatic-local-1",
        meeting_id=meeting_id,
        body=body,
        meeting_date=meeting_date,
        source_kind=source_kind,
        source_title=source_title,
        source_url=source_url,
        source_sha256=hashlib.sha256(source_bytes).hexdigest(),
        source_note=source_note,
        summary_text=result["summary_text"],
        model_used=result["model_used"],
        generation_mode="saved-response-replay",
        generated_at=instant,
        published_at=instant,
        input_identity=identity,
    )
    store_snapshot(snapshot, directory)
    return snapshot


def store_snapshot(snapshot, directory):
    """Publish a completed local response atomically; no editorial or approval decision."""
    directory = preview_location(directory)
    target = directory / f"meeting-{snapshot.meeting_id}.json"
    if target.exists():
        prior = load_snapshot(directory, snapshot.meeting_id)
        if prior.body != snapshot.body or prior.meeting_date != snapshot.meeting_date:
            raise ValueError("meeting ID already belongs to another body/date")
    directory.mkdir(parents=True, exist_ok=True)
    # One replace makes this generated result immediately visible at the stable local URL.
    _atomic_bytes(target, snapshot.model_dump_json(indent=2).encode("utf-8"))


def _atomic_bytes(target, data):
    handle, temporary = tempfile.mkstemp(prefix=".pending-", dir=target.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def export_page(snapshot, directory):
    """Convenience saved HTML; the local app reads the atomic JSON snapshot directly."""
    directory = preview_location(directory)
    page = render_snapshot(snapshot, stylesheet="site.css")
    target = directory / f"meeting-{snapshot.meeting_id}.html"
    _atomic_bytes(directory / "site.css", (BASE / "static/site.css").read_bytes())
    _atomic_bytes(target, page.encode("utf-8"))
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--saved-response", required=True, type=Path)
    parser.add_argument("--meeting-id", required=True, type=int)
    parser.add_argument("--body", required=True)
    parser.add_argument("--meeting-date", required=True)
    parser.add_argument(
        "--source-kind", required=True, choices=("agenda", "packet", "minutes", "recording")
    )
    parser.add_argument("--source-title", required=True)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--source-note", default="Saved source material; coverage may be partial.")
    args = parser.parse_args()
    try:
        snapshot = publish(
            args.output,
            meeting_id=args.meeting_id,
            body=args.body,
            meeting_date=args.meeting_date,
            source_kind=args.source_kind,
            source_title=args.source_title,
            source_url=args.source_url,
            source_note=args.source_note,
            source_path=args.source,
            saved_response_path=args.saved_response,
        )
        page = export_page(snapshot, args.output)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Local preview failed: {exc}\n")
    print(
        json.dumps(
            {
                "page": str(page),
                "local_url": f"/meetings/{snapshot.meeting_id}",
                "generation_mode": snapshot.generation_mode,
                "live_publication": False,
            }
        )
    )


if __name__ == "__main__":
    main()
