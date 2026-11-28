"""Disposable-only migration rehearsal for the public meeting-record schema.

This module deliberately refuses every mutating operation unless the target database has
the marker produced by ``create-copy`` and is not either known live database path. It is
not imported by the FastAPI application or the scheduler.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from api.config import settings
from api.public_record_contract import (
    PublicRecordContract,
    canonical_contract_json,
    contract_sha256,
    load_public_record_contract,
)
from api.public_record_sources import source_origin_fingerprint as source_origin_fingerprint
from api.public_schema import load_migrations as schema_migrations
from api.public_schema import validate_public_schema

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = REPO_ROOT / "migrations" / "public"
MEETING_177_CONTRACT = REPO_ROOT / "public_records" / "meeting-177-v1.json"
PRIVATE_TABLES = (
    "bodies",
    "meetings",
    "documents",
    "summaries",
    "source_check_runs",
    "meeting_videos",
    "meeting_recordings",
)
PUBLIC_TABLES = (
    "schema_migrations",
    "public_bodies",
    "public_meetings",
    "public_meeting_legacy_links",
    "public_sources",
    "public_meeting_sources",
    "public_record_versions",
    "public_record_actions",
    "topics",
    "public_record_topics",
)


class RehearsalSafetyError(RuntimeError):
    """Raised when a path is not a marked disposable database copy."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _resolved(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(left)) == os.path.normcase(str(right))


def _same_file(left: Path, right: Path) -> bool:
    try:
        return left.exists() and right.exists() and os.path.samefile(left, right)
    except OSError:
        return False


def filesystem_identity(path: str | Path) -> dict[str, Any]:
    """Return the filesystem object identity used to bind a copy marker.

    CPython exposes the Windows volume/file index through ``st_dev`` and ``st_ino``.
    The same fields provide device/inode identity on POSIX test hosts.
    """
    stat_result = _resolved(path).stat()
    if stat_result.st_ino == 0:
        raise RehearsalSafetyError("filesystem does not expose a stable file identity")
    return {
        "scheme": "windows-file-index" if os.name == "nt" else "posix-device-inode",
        "device": int(stat_result.st_dev),
        "inode": int(stat_result.st_ino),
        "link_count": int(stat_result.st_nlink),
    }


def known_live_database_paths() -> tuple[Path, ...]:
    candidates = (_resolved(REPO_ROOT / "plainville.db"), _resolved(settings.db_path))
    unique: list[Path] = []
    for candidate in candidates:
        if not any(_same_path(candidate, existing) for existing in unique):
            unique.append(candidate)
    return tuple(unique)


def marker_path(db_path: str | Path) -> Path:
    path = _resolved(db_path)
    return path.with_name(path.name + ".phase2-disposable.json")


def _assert_not_live(path: Path) -> None:
    if any(
        _same_path(path, live_path) or _same_file(path, live_path)
        for live_path in known_live_database_paths()
    ):
        raise RehearsalSafetyError(f"refusing live database path: {path}")


def assert_disposable_database(db_path: str | Path) -> tuple[Path, dict[str, Any]]:
    path = _resolved(db_path)
    _assert_not_live(path)
    marker = marker_path(path)
    if not path.is_file() or not marker.is_file():
        raise RehearsalSafetyError(
            "target must be an existing disposable copy with its Phase 2 marker"
        )
    marker_data = json.loads(marker.read_text(encoding="utf-8"))
    if marker_data.get("kind") != "plainville-public-record-phase2-disposable-copy":
        raise RehearsalSafetyError("disposable marker kind is invalid")
    if not _same_path(path, _resolved(marker_data.get("database_path", ""))):
        raise RehearsalSafetyError("disposable marker does not match target path")
    expected_identity = marker_data.get("database_identity")
    if not isinstance(expected_identity, dict):
        raise RehearsalSafetyError("disposable marker has no filesystem identity")
    actual_identity = filesystem_identity(path)
    if actual_identity["link_count"] != 1:
        raise RehearsalSafetyError("disposable database has hard links")
    identity_fields = ("scheme", "device", "inode")
    if any(actual_identity[field] != expected_identity.get(field) for field in identity_fields):
        raise RehearsalSafetyError("marked database filesystem identity changed")
    return path, marker_data


def _read_only_connection(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _write_connection(path: Path, expected_identity: dict[str, Any]) -> sqlite3.Connection:
    before = filesystem_identity(path)
    if before["link_count"] != 1 or any(
        before[field] != expected_identity.get(field) for field in ("scheme", "device", "inode")
    ):
        raise RehearsalSafetyError("database identity changed before write connection")
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    after = filesystem_identity(path)
    if after["link_count"] != 1 or any(
        after[field] != expected_identity.get(field) for field in ("scheme", "device", "inode")
    ):
        connection.close()
        raise RehearsalSafetyError("database identity changed while opening write connection")
    return connection


def _json_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"bytes_hex": value.hex()}
    return value


def _table_fingerprint(connection: sqlite3.Connection, table: str) -> tuple[int, str]:
    columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]
    if not columns:
        raise RuntimeError(f"required private table is missing: {table}")
    primary_keys = [
        row[1]
        for row in sorted(
            connection.execute(f'PRAGMA table_info("{table}")'), key=lambda row: row[5]
        )
        if row[5]
    ]
    order_columns = primary_keys or columns
    quoted_columns = ", ".join(f'"{column}"' for column in columns)
    quoted_order = ", ".join(f'"{column}"' for column in order_columns)
    rows = [
        [_json_value(row[column]) for column in columns]
        for row in connection.execute(
            f'SELECT {quoted_columns} FROM "{table}" ORDER BY {quoted_order}'
        )
    ]
    payload = json.dumps(
        {"columns": columns, "rows": rows},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return len(rows), hashlib.sha256(payload).hexdigest()


def private_snapshot(connection: sqlite3.Connection) -> dict[str, Any]:
    tables: dict[str, dict[str, Any]] = {}
    for table in PRIVATE_TABLES:
        row_count, fingerprint = _table_fingerprint(connection, table)
        tables[table] = {"row_count": row_count, "sha256": fingerprint}

    documents = connection.execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN summarized = 1 THEN 1 ELSE 0 END) AS summarized,
               SUM(CASE WHEN alerted = 1 THEN 1 ELSE 0 END) AS alerted
        FROM documents
        """
    ).fetchone()
    summaries = connection.execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN digest_sent_at IS NULL THEN 1 ELSE 0 END) AS unsent,
               SUM(CASE WHEN digest_sent_at IS NOT NULL THEN 1 ELSE 0 END) AS sent
        FROM summaries
        """
    ).fetchone()
    videos = connection.execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN digest_sent_at IS NULL THEN 1 ELSE 0 END) AS unsent,
               SUM(CASE WHEN digest_sent_at IS NOT NULL THEN 1 ELSE 0 END) AS sent
        FROM meeting_videos
        """
    ).fetchone()
    recording_statuses = {
        row["transcript_status"]: row["count"]
        for row in connection.execute(
            """
            SELECT transcript_status, COUNT(*) AS count
            FROM meeting_recordings
            GROUP BY transcript_status
            ORDER BY transcript_status
            """
        )
    }
    return {
        "tables": tables,
        "delivery_flags": {
            "documents": {key: int(documents[key] or 0) for key in documents.keys()},
            "summaries": {key: int(summaries[key] or 0) for key in summaries.keys()},
            "meeting_videos": {key: int(videos[key] or 0) for key in videos.keys()},
            "meeting_recordings_by_status": recording_statuses,
        },
    }


def create_disposable_copy(source_path: str | Path, db_path: str | Path) -> dict[str, Any]:
    source = _resolved(source_path)
    target = _resolved(db_path)
    _assert_not_live(target)
    if not source.is_file():
        raise FileNotFoundError(source)
    if target.exists() or marker_path(target).exists():
        raise RehearsalSafetyError("disposable database or marker already exists")
    target.parent.mkdir(parents=True, exist_ok=True)

    source_connection = _read_only_connection(source)
    target_connection = sqlite3.connect(target)
    try:
        source_connection.backup(target_connection)
        target_connection.commit()
    except Exception:
        target_connection.close()
        source_connection.close()
        target.unlink(missing_ok=True)
        raise
    finally:
        if source_connection:
            source_connection.close()
        if target_connection:
            target_connection.close()

    copied_connection = _read_only_connection(target)
    try:
        baseline = private_snapshot(copied_connection)
    finally:
        copied_connection.close()
    marker_data = {
        "kind": "plainville-public-record-phase2-disposable-copy",
        "database_path": str(target),
        "source_path": str(source),
        "created_at": _now(),
        "source_file_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "database_identity": filesystem_identity(target),
        "baseline_private_snapshot": baseline,
    }
    marker_path(target).write_text(
        json.dumps(marker_data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return marker_data


def load_migrations():
    return schema_migrations(MIGRATIONS_DIR)


def _execute_sql(connection: sqlite3.Connection, sql: str) -> None:
    statement = ""
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            if statement.strip():
                connection.execute(statement)
            statement = ""
    if statement.strip():
        raise RuntimeError("incomplete SQL statement in migration")


def _applied_migrations(connection: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    if not exists:
        return {}
    return {
        row["version"]: dict(row)
        for row in connection.execute("SELECT * FROM schema_migrations ORDER BY version")
    }


def apply_migrations(db_path: str | Path) -> dict[str, Any]:
    path, marker = assert_disposable_database(db_path)
    connection = _write_connection(path, marker["database_identity"])
    applied_now: list[int] = []
    skipped: list[int] = []
    try:
        validate_public_schema(connection, migrations=load_migrations(), allow_prefix=True)
        applied = _applied_migrations(connection)
        for migration in load_migrations():
            existing = applied.get(migration.version)
            if existing:
                if existing["name"] != migration.name or existing["checksum"] != migration.checksum:
                    raise RuntimeError(
                        f"migration {migration.version:04d} checksum or name mismatch"
                    )
                skipped.append(migration.version)
                continue
            connection.execute("BEGIN IMMEDIATE")
            try:
                _execute_sql(connection, migration.up_path.read_text(encoding="utf-8"))
                connection.execute(
                    """
                    INSERT INTO schema_migrations (version, name, checksum, applied_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (migration.version, migration.name, migration.checksum, _now()),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            applied[migration.version] = {
                "version": migration.version,
                "name": migration.name,
                "checksum": migration.checksum,
            }
            applied_now.append(migration.version)
    finally:
        connection.close()
    return {"database_path": str(path), "applied": applied_now, "already_applied": skipped}


def rollback_migrations(db_path: str | Path) -> dict[str, Any]:
    path, marker = assert_disposable_database(db_path)
    connection = _write_connection(path, marker["database_identity"])
    rolled_back: list[int] = []
    try:
        validate_public_schema(connection, migrations=load_migrations(), allow_prefix=True)
        applied = _applied_migrations(connection)
        migration_by_version = {migration.version: migration for migration in load_migrations()}
        unknown = set(applied) - set(migration_by_version)
        if unknown:
            raise RuntimeError(f"cannot roll back unknown migration versions: {sorted(unknown)}")
        for version in sorted(applied, reverse=True):
            migration = migration_by_version[version]
            if applied[version]["checksum"] != migration.checksum:
                raise RuntimeError(f"migration {version:04d} checksum mismatch")
            connection.execute("BEGIN IMMEDIATE")
            try:
                connection.execute("DELETE FROM schema_migrations WHERE version = ?", (version,))
                _execute_sql(connection, migration.down_path.read_text(encoding="utf-8"))
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            rolled_back.append(version)
    finally:
        connection.close()
    return {"database_path": str(path), "rolled_back": rolled_back}


def _require_schema(connection: sqlite3.Connection) -> None:
    if validate_public_schema(connection, migrations=load_migrations()) != "compatible":
        raise RuntimeError("all public-record migrations must be applied before persistence")


def _source_set_sha256(record: PublicRecordContract) -> str:
    sources = sorted(
        (source.source_key, source.fingerprint_kind, source.fingerprint_sha256)
        for source in record.provenance.sources
    )
    payload = json.dumps(sources, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _require_equal(actual: dict[str, Any], expected: dict[str, Any], label: str) -> None:
    mismatches = {
        key: {"expected": value, "actual": actual.get(key)}
        for key, value in expected.items()
        if actual.get(key) != value
    }
    if mismatches:
        raise RuntimeError(f"{label} identity mismatch: {mismatches}")


def persist_public_record(db_path: str | Path, record: PublicRecordContract) -> dict[str, Any]:
    """Import private candidates only; publication requires the operator workflow."""
    record = PublicRecordContract.model_validate_json(canonical_contract_json(record))
    if record.publication_state not in {"draft", "validated"}:
        raise RuntimeError("public state changes require an explicit workflow action")
    path, marker = assert_disposable_database(db_path)
    connection = _write_connection(path, marker["database_identity"])
    try:
        connection.execute("BEGIN IMMEDIATE")
        result = _persist_on_connection(connection, path, record)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _persist_on_connection(connection, path, record):
    """Internal transaction participant; the caller owns commit/rollback."""
    content_json = canonical_contract_json(record)
    content_hash = contract_sha256(record)
    created_at = _now()
    _require_schema(connection)
    meeting = connection.execute(
        "SELECT id, body_slug, meeting_date FROM meetings WHERE id = ?",
        (record.meeting.legacy_meeting_id,),
    ).fetchone()
    if meeting is None:
        raise RuntimeError("legacy meeting is missing")
    _require_equal(
        dict(meeting),
        {
            "id": record.meeting.legacy_meeting_id,
            "body_slug": record.meeting.private_body_key,
            "meeting_date": record.meeting.meeting_date,
        },
        "legacy meeting",
    )

    connection.execute(
        """
        INSERT OR IGNORE INTO public_bodies
            (public_slug, private_body_key, display_name, description, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            record.meeting.public_body_slug,
            record.meeting.private_body_key,
            record.meeting.body_name,
            "Source-backed public meeting records.",
            created_at,
        ),
    )
    public_body = connection.execute(
        "SELECT * FROM public_bodies WHERE public_slug = ?",
        (record.meeting.public_body_slug,),
    ).fetchone()
    _require_equal(
        dict(public_body),
        {
            "public_slug": record.meeting.public_body_slug,
            "private_body_key": record.meeting.private_body_key,
            "display_name": record.meeting.body_name,
        },
        "public body",
    )

    connection.execute(
        """
        INSERT OR IGNORE INTO public_meetings
            (meeting_key, public_body_id, meeting_date, session_label, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            record.meeting.meeting_key,
            public_body["id"],
            record.meeting.meeting_date,
            record.meeting.session_label,
            created_at,
        ),
    )
    public_meeting = connection.execute(
        "SELECT * FROM public_meetings WHERE meeting_key = ?",
        (record.meeting.meeting_key,),
    ).fetchone()
    _require_equal(
        dict(public_meeting),
        {
            "public_body_id": public_body["id"],
            "meeting_date": record.meeting.meeting_date,
            "session_label": record.meeting.session_label,
        },
        "public meeting",
    )
    connection.execute(
        """
        INSERT OR IGNORE INTO public_meeting_legacy_links
            (public_meeting_id, legacy_meeting_id, link_kind, linked_at)
        VALUES (?, ?, 'exact', ?)
        """,
        (public_meeting["id"], record.meeting.legacy_meeting_id, created_at),
    )
    legacy_link = connection.execute(
        """
        SELECT * FROM public_meeting_legacy_links
        WHERE public_meeting_id = ? AND legacy_meeting_id = ?
        """,
        (public_meeting["id"], record.meeting.legacy_meeting_id),
    ).fetchone()
    _require_equal(
        dict(legacy_link),
        {
            "legacy_meeting_id": record.meeting.legacy_meeting_id,
            "link_kind": "exact",
        },
        "legacy meeting link",
    )

    for source in record.provenance.sources:
        origin_type = source.origin.origin_type
        origin_document_id = None
        origin_video_id = None
        origin_recording_id = None
        if origin_type == "document":
            origin_document_id = source.origin.document_id
            origin_row = connection.execute(
                """
                SELECT id, meeting_id, body_slug, meeting_date, doc_type, title,
                       source_url, fetched_at, content_text
                FROM documents WHERE id = ?
                """,
                (origin_document_id,),
            ).fetchone()
            if origin_row is None:
                raise RuntimeError(f"document origin is missing: {origin_document_id}")
            actual_fingerprint = hashlib.sha256(
                str(origin_row["content_text"] or "").encode("utf-8")
            ).hexdigest()
            expected_origin = {
                "id": origin_document_id,
                "meeting_id": record.meeting.legacy_meeting_id,
                "body_slug": record.meeting.private_body_key,
                "meeting_date": record.meeting.meeting_date,
                "doc_type": source.source_kind.title(),
                "title": source.title,
                "source_url": source.source_url,
                "fetched_at": source.retrieved_at.strftime("%Y-%m-%d %H:%M:%S"),
                "fingerprint_sha256": source.fingerprint_sha256,
            }
        elif origin_type == "meeting_video":
            origin_video_id = source.origin.meeting_video_id
            origin_row = connection.execute(
                """
                SELECT id, body_slug, meeting_date, title, source_url, video_provider,
                       provider_id, first_seen_at
                FROM meeting_videos WHERE id = ?
                """,
                (origin_video_id,),
            ).fetchone()
            if origin_row is None:
                raise RuntimeError(f"meeting video origin is missing: {origin_video_id}")
            actual_fingerprint = source_origin_fingerprint(origin_type, origin_row)
            expected_origin = {
                "id": origin_video_id,
                "body_slug": record.meeting.private_body_key,
                "meeting_date": record.meeting.meeting_date,
                "title": source.title,
                "source_url": source.source_url,
                "first_seen_at": source.retrieved_at.strftime("%Y-%m-%d %H:%M:%S"),
                "fingerprint_sha256": source.fingerprint_sha256,
            }
        else:
            origin_recording_id = source.origin.meeting_recording_id
            origin_row = connection.execute(
                """
                SELECT id, body_slug, meeting_date, title, provider, provider_id,
                       page_url, first_seen_at
                FROM meeting_recordings WHERE id = ?
                """,
                (origin_recording_id,),
            ).fetchone()
            if origin_row is None:
                raise RuntimeError(f"meeting recording origin is missing: {origin_recording_id}")
            actual_fingerprint = source_origin_fingerprint(origin_type, origin_row)
            expected_origin = {
                "id": origin_recording_id,
                "body_slug": record.meeting.private_body_key,
                "meeting_date": record.meeting.meeting_date,
                "title": source.title,
                "page_url": source.source_url,
                "first_seen_at": source.retrieved_at.strftime("%Y-%m-%d %H:%M:%S"),
                "fingerprint_sha256": source.fingerprint_sha256,
            }
        _require_equal(
            dict(origin_row) | {"fingerprint_sha256": actual_fingerprint},
            expected_origin,
            f"{origin_type} source {source.source_key}",
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO public_sources
                (source_key, origin_type, origin_document_id, origin_video_id,
                 origin_recording_id, source_kind, title, source_url, fingerprint_kind,
                 fingerprint_sha256, retrieved_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source.source_key,
                origin_type,
                origin_document_id,
                origin_video_id,
                origin_recording_id,
                source.source_kind,
                source.title,
                source.source_url,
                source.fingerprint_kind,
                source.fingerprint_sha256,
                source.retrieved_at.isoformat(),
                created_at,
            ),
        )
        public_source = connection.execute(
            "SELECT * FROM public_sources WHERE source_key = ?", (source.source_key,)
        ).fetchone()
        _require_equal(
            dict(public_source),
            {
                "origin_type": origin_type,
                "origin_document_id": origin_document_id,
                "origin_video_id": origin_video_id,
                "origin_recording_id": origin_recording_id,
                "source_kind": source.source_kind,
                "title": source.title,
                "source_url": source.source_url,
                "fingerprint_kind": source.fingerprint_kind,
                "fingerprint_sha256": source.fingerprint_sha256,
                "retrieved_at": source.retrieved_at.isoformat(),
            },
            f"public source {source.source_key}",
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO public_meeting_sources
                (public_meeting_id, public_source_id, source_role, matching_state,
                 locator_scheme, linked_at)
            VALUES (?, ?, ?, 'matched', ?, ?)
            """,
            (
                public_meeting["id"],
                public_source["id"],
                "primary" if origin_type == "document" else "supporting",
                "section" if origin_type == "document" else "timestamp",
                created_at,
            ),
        )

    existing_version = connection.execute(
        """
        SELECT id, record_key, content_sha256 FROM public_record_versions
        WHERE public_meeting_id = ? AND version_number = ?
        """,
        (public_meeting["id"], record.record_version),
    ).fetchone()
    if existing_version:
        if existing_version["record_key"] != record.record_key:
            raise RuntimeError("record version identity changed its record_key")
        if existing_version["content_sha256"] != content_hash:
            raise RuntimeError("record version already exists with different immutable content")
        return {
            "database_path": str(path),
            "record_version_id": existing_version["id"],
            "content_sha256": content_hash,
            "inserted": False,
        }

    latest = connection.execute(
        "SELECT version_number FROM public_record_versions WHERE public_meeting_id = ? "
        "ORDER BY version_number DESC LIMIT 1",
        (public_meeting["id"],),
    ).fetchone()
    if record.record_version != (latest["version_number"] + 1 if latest else 1):
        raise RuntimeError("new snapshot must immediately follow the current version")
    supersedes_id = None
    if record.provenance.supersedes_record_version is not None:
        superseded = connection.execute(
            """
            SELECT id, public_meeting_id, record_key FROM public_record_versions
            WHERE public_meeting_id = ? AND version_number = ?
            """,
            (public_meeting["id"], record.provenance.supersedes_record_version),
        ).fetchone()
        if superseded is None:
            raise RuntimeError("superseded public record version does not exist")
        if (
            superseded["public_meeting_id"] != public_meeting["id"]
            or superseded["record_key"] != record.record_key
        ):
            raise RuntimeError(
                "new record version must preserve predecessor meeting and record_key"
            )
        supersedes_id = superseded["id"]

    cursor = connection.execute(
        """
        INSERT INTO public_record_versions
            (public_meeting_id, record_key, version_number, contract_version,
             content_json, content_sha256, source_set_sha256, evidence_basis,
             publication_state, prepared_at, prepared_by, supersedes_version_id,
             supersession_reason, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            public_meeting["id"],
            record.record_key,
            record.record_version,
            record.contract_version,
            content_json,
            content_hash,
            _source_set_sha256(record),
            record.evidence_basis.kind,
            record.publication_state,
            record.provenance.prepared_at.isoformat(),
            record.provenance.prepared_by,
            supersedes_id,
            record.provenance.supersession_reason,
            created_at,
        ),
    )
    version_id = cursor.lastrowid
    for topic in record.topics:
        connection.execute(
            """
            INSERT OR IGNORE INTO topics (slug, display_name, created_at)
            VALUES (?, ?, ?)
            """,
            (topic.slug, topic.label, created_at),
        )
        topic_row = connection.execute(
            "SELECT * FROM topics WHERE slug = ?", (topic.slug,)
        ).fetchone()
        _require_equal(dict(topic_row), {"display_name": topic.label}, f"topic {topic.slug}")
        connection.execute(
            """
            INSERT INTO public_record_topics (public_record_version_id, topic_id)
            VALUES (?, ?)
            """,
            (version_id, topic_row["id"]),
        )
    return {
        "database_path": str(path),
        "record_version_id": version_id,
        "content_sha256": content_hash,
        "inserted": True,
    }


def inspect_rehearsal(db_path: str | Path) -> dict[str, Any]:
    path, marker = assert_disposable_database(db_path)
    connection = _read_only_connection(path)
    try:
        current_private = private_snapshot(connection)
        applied = list(_applied_migrations(connection).values())
        existing_tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        public_counts = {
            table: connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            for table in PUBLIC_TABLES
            if table in existing_tables
        }
        versions = []
        if "public_record_versions" in existing_tables:
            versions = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT record_key, version_number, contract_version, content_sha256,
                           source_set_sha256, evidence_basis, publication_state,
                           supersedes_version_id, supersession_reason
                    FROM public_record_versions
                    ORDER BY record_key, version_number
                    """
                )
            ]
        return {
            "database_path": str(path),
            "query_only": connection.execute("PRAGMA query_only").fetchone()[0] == 1,
            "applied_migrations": applied,
            "public_table_counts": public_counts,
            "public_record_versions": versions,
            "private_unchanged": current_private == marker["baseline_private_snapshot"],
            "baseline_private_snapshot": marker["baseline_private_snapshot"],
            "current_private_snapshot": current_private,
        }
    finally:
        connection.close()


def _print_json(value: Any) -> None:
    print(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    copy_parser = subparsers.add_parser("create-copy")
    copy_parser.add_argument("--source", required=True)
    copy_parser.add_argument("--db", required=True)

    for command in ("apply", "inspect", "rollback"):
        command_parser = subparsers.add_parser(command)
        command_parser.add_argument("--db", required=True)

    seed_parser = subparsers.add_parser("seed-meeting-177")
    seed_parser.add_argument("--db", required=True)
    seed_parser.add_argument("--contract", default=str(MEETING_177_CONTRACT))

    schema_parser = subparsers.add_parser("contract-schema")
    schema_parser.add_argument("--compact", action="store_true")

    args = parser.parse_args()
    if args.command == "create-copy":
        result = create_disposable_copy(args.source, args.db)
    elif args.command == "apply":
        result = apply_migrations(args.db)
    elif args.command == "inspect":
        result = inspect_rehearsal(args.db)
    elif args.command == "rollback":
        result = rollback_migrations(args.db)
    elif args.command == "seed-meeting-177":
        record = load_public_record_contract(args.contract)
        result = persist_public_record(args.db, record)
    else:
        schema = PublicRecordContract.model_json_schema()
        if args.compact:
            print(json.dumps(schema, sort_keys=True, separators=(",", ":")))
            return
        result = schema
    _print_json(result)


if __name__ == "__main__":
    main()
