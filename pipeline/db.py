"""pipeline/db.py — SQLite database layer for plainville-transparency-v3."""

from __future__ import annotations

import logging
import sqlite3

logger = logging.getLogger(__name__)

_DDL = """
CREATE TABLE IF NOT EXISTS bodies (
    slug         TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    visible      INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS meetings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    body_slug    TEXT NOT NULL,
    meeting_date TEXT NOT NULL,
    UNIQUE (body_slug, meeting_date)
);

CREATE TABLE IF NOT EXISTS documents (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    body_slug       TEXT NOT NULL,
    meeting_id      INTEGER REFERENCES meetings(id),
    meeting_date    TEXT,
    doc_type        TEXT NOT NULL,
    title           TEXT,
    source_url      TEXT NOT NULL UNIQUE,
    document_format TEXT NOT NULL DEFAULT 'unknown',
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now')),
    content_text    TEXT,
    summarized      INTEGER NOT NULL DEFAULT 0,
    alerted         INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS summaries (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id    INTEGER NOT NULL UNIQUE REFERENCES documents(id),
    body_slug      TEXT NOT NULL,
    meeting_date   TEXT,
    summary_text   TEXT NOT NULL,
    model_used     TEXT NOT NULL,
    input_tokens   INTEGER NOT NULL DEFAULT 0,
    output_tokens  INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    digest_sent_at TEXT
);

CREATE TABLE IF NOT EXISTS source_check_runs (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id                  TEXT NOT NULL,
    source_key              TEXT NOT NULL,
    scraper_name            TEXT NOT NULL,
    body_slug               TEXT NOT NULL,
    check_mode              TEXT NOT NULL DEFAULT 'recent'
                                CHECK (check_mode IN ('recent', 'full', 'dry_run')),
    status                  TEXT NOT NULL
                                CHECK (status IN ('success', 'partial', 'failed', 'skipped')),
    started_at              TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at             TEXT,
    meetings_found          INTEGER NOT NULL DEFAULT 0,
    documents_found         INTEGER NOT NULL DEFAULT 0,
    documents_inserted      INTEGER NOT NULL DEFAULT 0,
    documents_skipped       INTEGER NOT NULL DEFAULT 0,
    errors_count            INTEGER NOT NULL DEFAULT 0,
    error_summary           TEXT,
    latest_document_date    TEXT,
    latest_source_url       TEXT,
    artifact_path           TEXT,
    created_at              TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_source_check_runs_body_time
ON source_check_runs (body_slug, started_at);

CREATE INDEX IF NOT EXISTS idx_source_check_runs_run
ON source_check_runs (run_id);

CREATE TABLE IF NOT EXISTS meeting_videos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    body_slug       TEXT NOT NULL,
    meeting_date    TEXT,
    title           TEXT NOT NULL,
    source_url      TEXT NOT NULL UNIQUE,
    video_provider  TEXT NOT NULL,
    provider_id     TEXT NOT NULL,
    thumbnail_url   TEXT,
    first_seen_at   TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen_at    TEXT NOT NULL DEFAULT (datetime('now')),
    baseline_seen   INTEGER NOT NULL DEFAULT 0,
    digest_sent_at  TEXT
);

CREATE INDEX IF NOT EXISTS idx_meeting_videos_body_seen
ON meeting_videos (body_slug, first_seen_at);

CREATE TABLE IF NOT EXISTS meeting_recordings (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_video_id    INTEGER REFERENCES meeting_videos(id),
    body_slug           TEXT NOT NULL,
    meeting_date        TEXT,
    title               TEXT NOT NULL,
    provider            TEXT NOT NULL,
    provider_id         TEXT NOT NULL,
    page_url            TEXT NOT NULL,
    playback_url        TEXT,
    thumbnail_url       TEXT,
    first_seen_at       TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen_at        TEXT NOT NULL DEFAULT (datetime('now')),
    transcript_status   TEXT NOT NULL DEFAULT 'not_started'
                            CHECK (transcript_status IN (
                                'not_started',
                                'queued',
                                'caption_found',
                                'transcribed',
                                'failed',
                                'skipped'
                            )),
    transcript_path     TEXT,
    summary_path        TEXT,
    error_summary       TEXT,
    UNIQUE (meeting_video_id),
    UNIQUE (provider, provider_id)
);

CREATE INDEX IF NOT EXISTS idx_meeting_recordings_queue
ON meeting_recordings (body_slug, transcript_status, first_seen_at);
"""


class DB:
    def __init__(self, db_path: str = "plainville.db") -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> None:
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(_DDL)
        self._migrate()
        self._conn.commit()

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def _migrate(self) -> None:
        assert self._conn is not None
        summary_columns = {
            row["name"] for row in self._conn.execute("PRAGMA table_info(summaries)").fetchall()
        }
        if "digest_sent_at" not in summary_columns:
            self._conn.execute("ALTER TABLE summaries ADD COLUMN digest_sent_at TEXT")
            self._conn.execute(
                """
                UPDATE summaries
                SET digest_sent_at = created_at
                WHERE digest_sent_at IS NULL
                """
            )

    def __enter__(self) -> DB:
        self.connect()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        assert self._conn is not None
        cur = self._conn.cursor()
        cur.execute(sql, params)
        return cur

    def fetchone(self, sql: str, params: tuple = ()) -> dict | None:
        cur = self.execute(sql, params)
        row = cur.fetchone()
        return dict(row) if row else None

    def fetchall(self, sql: str, params: tuple = ()) -> list[dict]:
        cur = self.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]

    def commit(self) -> None:
        assert self._conn is not None
        self._conn.commit()


def get_db(db_path: str = "plainville.db") -> DB:
    db = DB(db_path)
    db.connect()
    return db


def ensure_body(db: DB, slug: str, display_name: str | None = None) -> None:
    db.execute(
        "INSERT OR IGNORE INTO bodies (slug, display_name) VALUES (?, ?)",
        (slug, display_name or slug),
    )
    db.commit()


def url_already_fetched(db: DB, source_url: str) -> bool:
    return db.fetchone("SELECT id FROM documents WHERE source_url = ?", (source_url,)) is not None


def insert_document(db: DB, row: dict) -> int:
    """
    Insert a document row directly into the DB.  Returns the new document id.

    Required keys: body_slug, doc_type, source_url
    Optional keys: meeting_date, title, document_format, content_text
    """
    db.execute(
        "INSERT OR IGNORE INTO meetings (body_slug, meeting_date) VALUES (?, ?)",
        (row["body_slug"], row.get("meeting_date")),
    )
    meeting = db.fetchone(
        "SELECT id FROM meetings WHERE body_slug = ? AND meeting_date = ?",
        (row["body_slug"], row.get("meeting_date")),
    )
    meeting_id = meeting["id"] if meeting else None

    cur = db.execute(
        """
        INSERT INTO documents
            (body_slug, meeting_id, meeting_date, doc_type, title,
             source_url, document_format, content_text)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["body_slug"],
            meeting_id,
            row.get("meeting_date"),
            row["doc_type"],
            row.get("title"),
            row["source_url"],
            row.get("document_format", "unknown"),
            row.get("content_text"),
        ),
    )
    db.commit()
    return cur.lastrowid


def insert_source_check_run(db: DB, row: dict) -> int:
    """
    Insert one source-check evidence row and return its id.

    Required keys: run_id, source_key, scraper_name, body_slug, status
    Optional keys: check_mode, started_at, finished_at, meetings_found,
    documents_found, documents_inserted, documents_skipped, errors_count,
    error_summary, latest_document_date, latest_source_url, artifact_path
    """
    cur = db.execute(
        """
        INSERT INTO source_check_runs
            (run_id, source_key, scraper_name, body_slug, check_mode, status,
             started_at, finished_at, meetings_found, documents_found,
             documents_inserted, documents_skipped, errors_count, error_summary,
             latest_document_date, latest_source_url, artifact_path)
        VALUES (?, ?, ?, ?, ?, ?, COALESCE(?, datetime('now')), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["run_id"],
            row["source_key"],
            row["scraper_name"],
            row["body_slug"],
            row.get("check_mode", "recent"),
            row["status"],
            row.get("started_at"),
            row.get("finished_at"),
            row.get("meetings_found", 0),
            row.get("documents_found", 0),
            row.get("documents_inserted", 0),
            row.get("documents_skipped", 0),
            row.get("errors_count", 0),
            row.get("error_summary"),
            row.get("latest_document_date"),
            row.get("latest_source_url"),
            row.get("artifact_path"),
        ),
    )
    db.commit()
    return cur.lastrowid


def latest_source_check_by_body(db: DB, body_slug: str) -> dict | None:
    """Return the newest source-check row for a body, if one exists."""
    return db.fetchone(
        """
        SELECT *
        FROM source_check_runs
        WHERE body_slug = ?
        ORDER BY datetime(started_at) DESC, id DESC
        LIMIT 1
        """,
        (body_slug,),
    )


def insert_or_update_meeting_video(db: DB, row: dict, *, baseline_seen: bool = False) -> int:
    """
    Insert or refresh one discovered meeting video and return its id.

    Required keys: body_slug, title, source_url, video_provider, provider_id
    Optional keys: meeting_date, thumbnail_url
    """
    existing = db.fetchone(
        "SELECT id FROM meeting_videos WHERE source_url = ?",
        (row["source_url"],),
    )
    if existing:
        db.execute(
            """
            UPDATE meeting_videos
            SET title = ?,
                meeting_date = ?,
                video_provider = ?,
                provider_id = ?,
                thumbnail_url = ?,
                last_seen_at = datetime('now')
            WHERE id = ?
            """,
            (
                row["title"],
                row.get("meeting_date"),
                row["video_provider"],
                row["provider_id"],
                row.get("thumbnail_url"),
                existing["id"],
            ),
        )
        db.commit()
        return int(existing["id"])

    cur = db.execute(
        """
        INSERT INTO meeting_videos
            (body_slug, meeting_date, title, source_url, video_provider,
             provider_id, thumbnail_url, baseline_seen)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["body_slug"],
            row.get("meeting_date"),
            row["title"],
            row["source_url"],
            row["video_provider"],
            row["provider_id"],
            row.get("thumbnail_url"),
            1 if baseline_seen else 0,
        ),
    )
    db.commit()
    return cur.lastrowid


def count_meeting_videos(db: DB, *, body_slug: str | None = None) -> int:
    if body_slug:
        row = db.fetchone(
            "SELECT COUNT(*) AS count FROM meeting_videos WHERE body_slug = ?",
            (body_slug,),
        )
    else:
        row = db.fetchone("SELECT COUNT(*) AS count FROM meeting_videos")
    return int(row["count"] if row else 0)


def insert_or_update_meeting_recording(db: DB, row: dict) -> int:
    """
    Insert or refresh one recording metadata row and return its id.

    Required keys: body_slug, title, provider, provider_id, page_url
    Optional keys: meeting_video_id, meeting_date, playback_url, thumbnail_url,
    transcript_status, transcript_path, summary_path, error_summary
    """
    existing = db.fetchone(
        """
        SELECT id
        FROM meeting_recordings
        WHERE (meeting_video_id IS NOT NULL AND meeting_video_id = ?)
           OR (provider = ? AND provider_id = ?)
        """,
        (row.get("meeting_video_id"), row["provider"], row["provider_id"]),
    )
    if existing:
        db.execute(
            """
            UPDATE meeting_recordings
            SET meeting_video_id = COALESCE(?, meeting_video_id),
                body_slug = ?,
                meeting_date = ?,
                title = ?,
                page_url = ?,
                playback_url = ?,
                thumbnail_url = ?,
                last_seen_at = datetime('now')
            WHERE id = ?
            """,
            (
                row.get("meeting_video_id"),
                row["body_slug"],
                row.get("meeting_date"),
                row["title"],
                row["page_url"],
                row.get("playback_url"),
                row.get("thumbnail_url"),
                existing["id"],
            ),
        )
        db.commit()
        return int(existing["id"])

    cur = db.execute(
        """
        INSERT INTO meeting_recordings
            (meeting_video_id, body_slug, meeting_date, title, provider, provider_id,
             page_url, playback_url, thumbnail_url, transcript_status, transcript_path,
             summary_path, error_summary)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row.get("meeting_video_id"),
            row["body_slug"],
            row.get("meeting_date"),
            row["title"],
            row["provider"],
            row["provider_id"],
            row["page_url"],
            row.get("playback_url"),
            row.get("thumbnail_url"),
            row.get("transcript_status", "not_started"),
            row.get("transcript_path"),
            row.get("summary_path"),
            row.get("error_summary"),
        ),
    )
    db.commit()
    return cur.lastrowid


def list_recording_queue(
    db: DB,
    *,
    body_slug: str | None = None,
    limit: int | None = None,
) -> list[dict]:
    """Return recording metadata rows that have not been transcribed or skipped."""
    params: list[object] = []
    where = "WHERE transcript_status IN ('not_started', 'queued', 'caption_found', 'failed')"
    if body_slug:
        where += " AND body_slug = ?"
        params.append(body_slug)
    limit_clause = ""
    if limit is not None:
        limit_clause = " LIMIT ?"
        params.append(limit)
    return db.fetchall(
        f"""
        SELECT *
        FROM meeting_recordings
        {where}
        ORDER BY meeting_date DESC, first_seen_at DESC, id DESC
        {limit_clause}
        """,
        tuple(params),
    )


def update_meeting_recording_status(
    db: DB,
    recording_id: int,
    *,
    transcript_status: str,
    error_summary: str | None = None,
) -> None:
    """Update one recording queue status without touching transcript artifacts."""
    db.execute(
        """
        UPDATE meeting_recordings
        SET transcript_status = ?,
            error_summary = ?,
            last_seen_at = datetime('now')
        WHERE id = ?
        """,
        (transcript_status, error_summary, recording_id),
    )
    db.commit()
