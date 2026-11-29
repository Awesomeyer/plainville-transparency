"""Read-only snapshot/presentation for the separate local automatic-publication prototype."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from api.rendering import render_safe_markdown, safe_source_url

PREVIEW_ROOT = Path(__file__).resolve().parents[1] / "tmp" / "direct-publication-preview"
BASE = Path(__file__).resolve().parent
EASTERN = ZoneInfo("America/New_York")


class DocumentSource(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    document_id: int = Field(gt=0)
    title: str = Field(min_length=1)
    url: str
    kind: Literal["agenda", "packet", "minutes", "exhibit"]
    meeting_date: str
    media: Literal["pdf", "text"]
    saved_path: str = Field(min_length=1)
    retrieved_at: str

    @field_validator("url")
    @classmethod
    def official_url(cls, value):
        if not safe_source_url(value):
            raise ValueError("source URL is not an approved official link")
        return value


class RecordingSource(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    title: str = Field(min_length=1)
    url: str
    meeting_date: str
    transcript_path: str = Field(min_length=1)
    audio_seconds: float = Field(gt=0, allow_inf_nan=False)
    transcript_model: str = Field(min_length=1)
    segment_count: int = Field(gt=0)

    @field_validator("url")
    @classmethod
    def official_url(cls, value):
        if not safe_source_url(value):
            raise ValueError("recording URL is not an approved official link")
        return value


class Snapshot(BaseModel):
    """Storage shape only: deliberately no claim, verification or approval fields."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    format: Literal["automatic-local-1"]
    meeting_id: int = Field(gt=0)
    body: str = Field(min_length=1)
    meeting_date: str
    source_kind: Literal["agenda", "packet", "minutes", "recording"]
    source_title: str = Field(min_length=1)
    source_url: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_note: str
    summary_text: str = Field(min_length=1)
    model_used: str
    generation_mode: Literal["saved-response-replay", "codex-chatgpt"]
    generated_at: str
    published_at: str
    input_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    document_sources: list[DocumentSource] = Field(default_factory=list)
    completed_document_ids: list[int] = Field(default_factory=list)
    coverage_gaps: list[str] = Field(default_factory=list)
    recording_source: RecordingSource | None = None

    @model_validator(mode="after")
    def completed_sources_match(self):
        ids = [source.document_id for source in self.document_sources]
        same_meeting = all(
            source.meeting_date == self.meeting_date for source in self.document_sources
        )
        if ids != self.completed_document_ids or len(ids) != len(set(ids)) or not same_meeting:
            raise ValueError("completed IDs must match unique saved sources for this meeting")
        if self.recording_source and self.recording_source.meeting_date != self.meeting_date:
            raise ValueError("recording source must match this meeting date")
        return self

    @field_validator("meeting_date")
    @classmethod
    def calendar_date(cls, value):
        date.fromisoformat(value)
        return value

    @field_validator("generated_at", "published_at")
    @classmethod
    def timestamp(cls, value):
        if datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("timestamp requires timezone")
        return value

    @field_validator("summary_text")
    @classmethod
    def nonempty_generation(cls, value):
        if not value.strip():
            raise ValueError("generation returned no summary")
        return value


def preview_location(directory):
    directory = Path(directory).absolute()
    if (
        not directory.resolve().is_relative_to(PREVIEW_ROOT.resolve())
        or directory.resolve() == PREVIEW_ROOT.resolve()
    ):
        raise ValueError("preview directory must be below tmp/direct-publication-preview")
    for path in [directory, *directory.parents]:
        if path.exists() and (path.is_symlink() or path.is_junction()):
            raise ValueError("linked preview directory refused")
    return directory


def load_snapshot(directory, meeting_id):
    if type(meeting_id) is not int or meeting_id <= 0:
        raise ValueError("meeting ID must be a positive integer")
    path = preview_location(directory) / f"meeting-{meeting_id}.json"
    if path.is_symlink() or (path.exists() and path.stat().st_nlink != 1):
        raise ValueError("linked snapshot refused")
    snapshot = Snapshot.model_validate_json(path.read_text(encoding="utf-8"))
    if snapshot.meeting_id != meeting_id:
        raise ValueError("snapshot meeting identity differs from URL")
    return snapshot


def render_snapshot(snapshot, *, stylesheet="/static/site.css"):
    """Use the same page template; generated prose is not converted into checked claims."""
    meeting_date = date.fromisoformat(snapshot.meeting_date)
    kind = snapshot.source_kind
    source = {
        "source_key": "generated-input",
        "anchor": "generated-input",
        "public_source_id": None,
        "kind": kind,
        "title": snapshot.source_title,
        "source_url": snapshot.source_url,
        "description": snapshot.source_note,
    }
    documents = snapshot.document_sources
    recording = snapshot.recording_source
    sources = (
        [
            {
                "source_key": f"document-{item.document_id}",
                "anchor": f"document-{item.document_id}",
                "kind": item.kind,
                "title": item.title,
                "source_url": item.url,
                "description": "Saved agenda text" if item.media == "text" else "Saved PDF",
            }
            for item in documents
        ]
        if documents or recording
        else [source]
    )
    completeness = [
        {
            "label": item.kind.title(),
            "state": "Saved input",
            "tone": "available",
            "note": item.title,
            "sources": [],
        }
        for item in documents
    ]
    if recording:
        note = "Open the recording and seek to the time shown in each citation."
        sources.append(
            {
                "source_key": "recording",
                "anchor": "recording",
                "kind": "recording",
                "title": recording.title,
                "source_url": recording.url,
                "description": note,
            }
        )
        completeness.append(
            {
                "label": "Recording",
                "state": "Transcribed",
                "tone": "available",
                "note": recording.title,
                "sources": [],
            }
        )
    agenda_links = [item.url for item in documents if item.kind in {"agenda", "packet"}]
    if not documents and kind in {"agenda", "packet"} and safe_source_url(snapshot.source_url):
        agenda_links = [snapshot.source_url]
    updated = datetime.fromisoformat(snapshot.published_at).astimezone(EASTERN)
    record = {
        "body_name": snapshot.body,
        "meeting_date": snapshot.meeting_date,
        "date_label": f"{meeting_date:%B} {meeting_date.day}, {meeting_date.year}",
        "headline": f"{snapshot.body} meeting summary",
        "overview": f"Summaries generated from {snapshot.source_title}.",
        "publication": {
            "mode": "automatic",
            "updated_eastern": updated.strftime("%Y-%m-%d %H:%M %Z")
            if documents or recording
            else None,
            "date": datetime.fromisoformat(snapshot.published_at)
            .astimezone(UTC)
            .strftime("%Y-%m-%d %H:%M"),
            "generated_at": datetime.fromisoformat(snapshot.generated_at)
            .astimezone(UTC)
            .strftime("%Y-%m-%d %H:%M"),
        },
        "automatic_summary": snapshot.summary_text,
        "automatic_heading": "Meeting updates"
        if recording
        else {"agenda": "Agenda notes", "packet": "Exhibit summaries"}.get(kind, "Meeting updates"),
        "private_preview": (
            "Private local preview · saved-response replay. No new AI call or live publication."
            if snapshot.generation_mode == "saved-response-replay"
            else f"Private local preview · freshly generated by {snapshot.model_used} through "
            "ChatGPT-signed-in Codex. Not published live."
        ),
        "agenda_items": [],
        "meeting_updates": [],
        "outcomes": [],
        "topics": [],
        "caveats": snapshot.coverage_gaps,
        "record_kind": "AI-generated meeting summary",
        "basis": snapshot.source_note,
        "sources": sources,
        "history": [],
        "completeness": completeness
        or [
            {
                "label": kind.title(),
                "state": "Saved input",
                "tone": "available",
                "note": snapshot.source_note,
                "sources": [],
            }
        ],
        "generated_label": "AI-generated",
        "generated_note": "Automatically published without a separate factual verification "
        "or human approval. May contain errors; this is not official minutes.",
        "corrections_url": f"/corrections?meeting={snapshot.meeting_id}",
    }
    env = Environment(
        loader=FileSystemLoader(BASE / "templates"), autoescape=select_autoescape(("html", "xml"))
    )
    env.filters.update(md_to_html=render_safe_markdown, safe_source_url=safe_source_url)
    env.globals["url_for"] = lambda name, **kwargs: stylesheet
    return env.get_template("public_meeting.html").render(
        record=record,
        body_url="/",
        contact_email=None,
        agenda_links=agenda_links,
    )


def snapshot_index(directory):
    directory = preview_location(directory)
    return [
        load_snapshot(directory, int(path.stem.removeprefix("meeting-")))
        for path in sorted(directory.glob("meeting-*.json"))
    ]


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
