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
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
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
        self._conn.commit()

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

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
