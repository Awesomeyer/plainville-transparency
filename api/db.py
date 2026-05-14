"""api/db.py — Database dependency for the FastAPI app."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from api.config import settings
from pipeline.db import DB


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    yield


def get_db_dep(request: Request) -> Generator[DB, None, None]:
    """Open a DB connection for the current request and close it when done."""
    db = DB(db_path=settings.db_path)
    db.connect()
    try:
        yield db
    finally:
        db.close()
