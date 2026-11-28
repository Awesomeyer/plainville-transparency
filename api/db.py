"""api/db.py — Database dependency for the FastAPI app."""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request

from api.config import settings


class ReadOnlyDB:
    """Small query-only SQLite connection for public HTTP requests."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> None:
        uri = Path(self.db_path).resolve().as_uri() + "?mode=ro"
        self._conn = sqlite3.connect(uri, uri=True)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA query_only = ON")
        self._conn.execute("BEGIN")  # One consistent read snapshot for every public surface.

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        if self._conn is None:
            raise RuntimeError("Database is not connected")
        return self._conn.execute(sql, params)

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict | None:
        row = self.execute(sql, params).fetchone()
        return dict(row) if row else None

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict]:
        return [dict(row) for row in self.execute(sql, params).fetchall()]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    yield


def get_db_dep(request: Request) -> Generator[ReadOnlyDB, None, None]:
    """Open a query-only DB connection for the current public request."""
    db = ReadOnlyDB(db_path=settings.db_path)
    db.connect()
    try:
        yield db
    finally:
        db.close()
