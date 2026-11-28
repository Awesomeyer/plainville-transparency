"""Read-only official recording metadata, independent of generated-record eligibility."""

from __future__ import annotations

import hashlib
import json
import sqlite3

from api.public_record_contract import ProvenanceSource
from api.public_schema import SchemaCompatibilityError, validate_public_schema
from api.rendering import safe_source_url


def source_origin_fingerprint(origin_type, row) -> str:
    """Shared stable recording identity hash used by persistence and public metadata."""
    fields_by_origin = {
        "meeting_video": (
            "id",
            "body_slug",
            "meeting_date",
            "title",
            "source_url",
            "video_provider",
            "provider_id",
        ),
        "meeting_recording": (
            "id",
            "body_slug",
            "meeting_date",
            "title",
            "provider",
            "provider_id",
            "page_url",
        ),
    }
    if origin_type not in fields_by_origin:
        raise ValueError(f"metadata fingerprint is not defined for {origin_type}")
    payload = {
        field: {"bytes_hex": row[field].hex()} if isinstance(row[field], bytes) else row[field]
        for field in fields_by_origin[origin_type]
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def load_official_recordings(db, legacy_meeting_id: int) -> list[dict]:
    """Return only verified titles/URLs; never read contracts, citations or review payloads."""
    try:
        if validate_public_schema(db) != "compatible":
            return []
        meetings = db.fetchall(
            "SELECT pm.id, pm.meeting_date, pb.private_body_key, link.link_kind, "
            "m.body_slug, m.meeting_date AS legacy_date "
            "FROM public_meeting_legacy_links link "
            "LEFT JOIN public_meetings pm ON pm.id=link.public_meeting_id "
            "LEFT JOIN public_bodies pb ON pb.id=pm.public_body_id "
            "JOIN meetings m ON m.id=link.legacy_meeting_id "
            "WHERE link.legacy_meeting_id=?",
            (legacy_meeting_id,),
        )
        if len(meetings) != 1:
            return []
        meeting = meetings[0]
        if (
            meeting["link_kind"] != "exact"
            or meeting["private_body_key"] != meeting["body_slug"]
            or meeting["meeting_date"] != meeting["legacy_date"]
        ):
            return []
        rows = db.fetchall(
            "SELECT ps.* FROM public_sources ps "
            "JOIN public_meeting_sources pms ON pms.public_source_id=ps.id "
            "WHERE pms.public_meeting_id=? AND pms.matching_state='matched' "
            "AND ps.source_kind='recording' "
            "AND NOT EXISTS (SELECT 1 FROM public_meeting_sources other "
            "WHERE other.public_source_id=ps.id "
            "AND other.public_meeting_id<>pms.public_meeting_id) "
            "ORDER BY ps.id",
            (meeting["id"],),
        )
        recordings = []
        for row in rows:
            try:
                recording = _verified_recording(db, meeting, row)
            except (ValueError, KeyError, TypeError):
                continue
            if recording is not None and recording not in recordings:
                recordings.append(recording)
        return recordings
    except (sqlite3.DatabaseError, SchemaCompatibilityError, OSError):
        return []


def _verified_recording(db, meeting, row):
    origin_type = row["origin_type"]
    if origin_type not in {"meeting_video", "meeting_recording"}:
        return None
    column, table, url_column = (
        ("origin_video_id", "meeting_videos", "source_url")
        if origin_type == "meeting_video"
        else ("origin_recording_id", "meeting_recordings", "page_url")
    )
    if (
        any(
            row[key] is not None
            for key in {"origin_document_id", "origin_video_id", "origin_recording_id"} - {column}
        )
        or safe_source_url(row["source_url"]) is None
    ):
        return None
    source = ProvenanceSource.model_validate(
        {
            key: row[key]
            for key in (
                "source_key",
                "source_kind",
                "title",
                "source_url",
                "fingerprint_kind",
                "fingerprint_sha256",
                "retrieved_at",
            )
        }
        | {"origin": {"origin_type": origin_type, f"{origin_type}_id": row[column]}}
    )
    provider_columns = (
        "video_provider, source_url" if origin_type == "meeting_video" else "provider, page_url"
    )
    origin = db.fetchone(
        f"SELECT id, body_slug, meeting_date, title, provider_id, first_seen_at, "
        f"{provider_columns} FROM {table} WHERE id=?",
        (row[column],),
    )
    if origin is None or (
        origin["body_slug"] != meeting["private_body_key"]
        or origin["meeting_date"] != meeting["meeting_date"]
        or origin["title"] != source.title
        or origin[url_column] != source.source_url
        or origin["first_seen_at"] != source.retrieved_at.strftime("%Y-%m-%d %H:%M:%S")
        or source_origin_fingerprint(origin_type, origin) != source.fingerprint_sha256
    ):
        return None
    return {"title": source.title, "source_url": source.source_url}
