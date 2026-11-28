"""Read-only loader for validated, persisted public meeting records.

This module deliberately knows only the public schema and contract.  It does not import
the migration runner, initialize tables, or write to SQLite.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3

from pydantic import ValidationError

from api.db import ReadOnlyDB
from api.public_record_actions import replay_actions
from api.public_record_contract import PublicRecordContract, canonical_contract_json
from api.public_record_view import view_record
from api.public_schema import SchemaCompatibilityError, validate_public_schema


class RecordIntegrityError(ValueError):
    """A bounded public status, with no stored text or internal diagnostic."""


def _source_set_sha256(record: PublicRecordContract) -> str:
    sources = sorted(
        (source.source_key, source.fingerprint_kind, source.fingerprint_sha256)
        for source in record.provenance.sources
    )
    encoded = json.dumps(sources, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_persisted_public_record(db: ReadOnlyDB, legacy_meeting_id: int) -> tuple[dict | None, str]:
    """Load the one latest eligible public record, failing closed on any inconsistency."""
    try:
        if validate_public_schema(db) == "absent":
            return None, "persistent-storage-unavailable"
        return _load_compatible_record(db, legacy_meeting_id)
    except (sqlite3.DatabaseError, SchemaCompatibilityError, OSError):
        return None, "persistent-schema-invalid"


def _load_compatible_record(db, legacy_meeting_id):
    try:
        meeting, parsed = load_record_chain(db, legacy_meeting_id)
        action_rows = db.fetchall(
            "SELECT * FROM public_record_actions WHERE public_meeting_id = ? ORDER BY id",
            (meeting["id"],),
        )
        try:
            selected, history, _ = replay_actions(parsed, action_rows)
        except (ValueError, KeyError, TypeError):
            return None, "persistent-action-invalid"
        if selected is None:
            return None, (
                "persistent-record-withdrawn"
                if history and history[-1]["action"] == "withdraw"
                else "persistent-record-not-eligible"
            )
        latest = next(record for row, record in parsed if row["id"] == selected)
        ids = validate_sources(db, meeting["id"], latest)
        view = view_record(latest, ids)
        view["publication"] = history[-1]
        view["history"] = history
        return view, "persistent-ready"
    except RecordIntegrityError as exc:
        return None, str(exc)
    except ValueError:
        return None, "persistent-content-invalid"


def load_record_chain(db, legacy_meeting_id):
    meetings = db.fetchall(
        """
        SELECT pm.id, pm.meeting_key, pm.meeting_date, pm.session_label,
               pb.public_slug, pb.private_body_key, pb.display_name
        FROM public_meetings pm
        JOIN public_bodies pb ON pb.id = pm.public_body_id
        JOIN public_meeting_legacy_links link ON link.public_meeting_id = pm.id
        WHERE link.legacy_meeting_id = ? AND link.link_kind = 'exact'
        """,
        (legacy_meeting_id,),
    )
    if not meetings:
        raise RecordIntegrityError("persistent-record-missing")
    if len(meetings) != 1:
        raise RecordIntegrityError("persistent-meeting-ambiguous")
    meeting = meetings[0]

    rows = db.fetchall(
        """
        SELECT * FROM public_record_versions
        WHERE public_meeting_id = ?
        ORDER BY version_number ASC, id ASC
        """,
        (meeting["id"],),
    )
    if not rows:
        raise RecordIntegrityError("persistent-record-missing")

    parsed: list[tuple[dict, PublicRecordContract]] = []
    record_key: str | None = None
    prior_id: int | None = None
    for expected_version, row in enumerate(rows, start=1):
        try:
            record = PublicRecordContract.model_validate_json(row["content_json"])
        except ValidationError:
            raise RecordIntegrityError("persistent-content-invalid") from None
        if (
            row["version_number"] != expected_version
            or record.record_version != expected_version
            or row["contract_version"] != record.contract_version
            or row["publication_state"] != record.publication_state
            or row["evidence_basis"] != record.evidence_basis.kind
            or row["prepared_at"] != record.provenance.prepared_at.isoformat()
            or row["prepared_by"] != record.provenance.prepared_by
            or row["supersession_reason"] != record.provenance.supersession_reason
            or row["content_sha256"]
            != hashlib.sha256(canonical_contract_json(record).encode("utf-8")).hexdigest()
            or row["source_set_sha256"] != _source_set_sha256(record)
        ):
            raise RecordIntegrityError("persistent-version-invalid")
        if record_key is None:
            record_key = record.record_key
        if (
            record.record_key != row["record_key"]
            or record.record_key != record_key
            or record.meeting.legacy_meeting_id != legacy_meeting_id
        ):
            raise RecordIntegrityError("persistent-version-invalid")
        if (
            record.meeting.meeting_key != meeting["meeting_key"]
            or record.meeting.public_body_slug != meeting["public_slug"]
            or record.meeting.private_body_key != meeting["private_body_key"]
            or record.meeting.body_name != meeting["display_name"]
            or record.meeting.meeting_date != meeting["meeting_date"]
            or record.meeting.session_label != meeting["session_label"]
            or row["supersedes_version_id"] != prior_id
        ):
            raise RecordIntegrityError("persistent-chain-invalid")
        prior_id = row["id"]
        parsed.append((row, record))

    for _, record in parsed:
        validate_sources(db, meeting["id"], record)
    return meeting, parsed


def validate_sources(db, meeting_id, latest):
    source_keys = {source.source_key for source in latest.provenance.sources}
    source_key_placeholders = ", ".join("?" for _ in source_keys)
    source_rows = db.fetchall(
        f"""
        SELECT ps.id, ps.source_key, ps.origin_type, ps.origin_document_id,
               ps.origin_video_id, ps.origin_recording_id, ps.source_kind, ps.title,
               ps.source_url, ps.fingerprint_kind, ps.fingerprint_sha256, ps.retrieved_at,
               pms.matching_state
        FROM public_sources ps
        JOIN public_meeting_sources pms ON pms.public_source_id = ps.id
        WHERE pms.public_meeting_id = ? AND ps.source_key IN ({source_key_placeholders})
        """,
        (meeting_id, *sorted(source_keys)),
    )
    by_key = {row["source_key"]: row for row in source_rows}
    if len(by_key) != len(source_rows) or set(by_key) != source_keys:
        raise RecordIntegrityError("persistent-source-invalid")
    for source in latest.provenance.sources:
        row = by_key[source.source_key]
        origin_ids = {
            "document": row["origin_document_id"],
            "meeting_video": row["origin_video_id"],
            "meeting_recording": row["origin_recording_id"],
        }
        expected_id = getattr(source.origin, f"{source.origin.origin_type}_id")
        if (
            row["matching_state"] != "matched"
            or row["origin_type"] != source.origin.origin_type
            or origin_ids
            != {
                source.origin.origin_type: expected_id,
                **{key: None for key in origin_ids if key != source.origin.origin_type},
            }
            or any(
                row[key] != value
                for key, value in {
                    "source_kind": source.source_kind,
                    "title": source.title,
                    "source_url": source.source_url,
                    "fingerprint_kind": source.fingerprint_kind,
                    "fingerprint_sha256": source.fingerprint_sha256,
                    "retrieved_at": source.retrieved_at.isoformat(),
                }.items()
            )
        ):
            raise RecordIntegrityError("persistent-source-invalid")
    return {key: row["id"] for key, row in by_key.items()}


def public_history(db, legacy_meeting_id):
    """Only approved dates/notes; invalid chains never expose their history."""
    try:
        if validate_public_schema(db) != "compatible":
            return []
        meeting, parsed = load_record_chain(db, legacy_meeting_id)
        _, history, _ = replay_actions(
            parsed,
            db.fetchall(
                "SELECT * FROM public_record_actions WHERE public_meeting_id = ? ORDER BY id",
                (meeting["id"],),
            ),
        )
        return history
    except (
        ValueError,
        KeyError,
        TypeError,
        sqlite3.DatabaseError,
        SchemaCompatibilityError,
        OSError,
    ):
        return []
