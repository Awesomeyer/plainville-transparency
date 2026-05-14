"""
api/main.py — Plainville Transparency Project (v3).

Read-only public site. No admin routes, no authentication.

Run with:
    uv run uvicorn api.main:app --reload
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from api.db import lifespan
from api.routes import public

_BASE = Path(__file__).parent

app = FastAPI(
    title="Plainville Transparency",
    description="Public transparency portal for Plainville, MA.",
    version="0.3.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(_BASE / "static")), name="static")
app.include_router(public.router)
