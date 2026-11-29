"""Opt-in read-only preview app. Run only with the loopback-only CLI below."""

from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from api.automatic_summary import (
    BASE,
    EASTERN,
    load_snapshot,
    preview_location,
    render_snapshot,
)
from api.kp_pages import BODY, OFFICIAL_LISTING, catalog


def create_app(directory):
    directory = preview_location(directory)
    app = FastAPI(
        title="Private automatic-publication preview",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    templates = Jinja2Templates(directory=str(BASE / "templates"))

    def entries():
        try:
            return catalog(directory)
        except (ValueError, OSError, sqlite3.Error) as exc:
            raise HTTPException(503, "Meeting information is temporarily unavailable") from exc

    def page(request, template, **context):
        return templates.TemplateResponse(
            request, template, {"body": BODY, "official_listing": OFFICIAL_LISTING, **context}
        )

    @app.middleware("http")
    async def private_response(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        today = datetime.now(EASTERN).date().isoformat()
        items = list(entries().values())
        upcoming = sorted(
            (item for item in items if item["day"] >= today),
            key=lambda item: (item["day"], item["id"]),
        )
        recent = sorted(
            (item for item in items if item["day"] < today and item["snapshot"]),
            key=lambda item: (item["day"], item["id"]),
            reverse=True,
        )
        return page(request, "kp_home.html", upcoming=upcoming[:6], recent=recent[:12])

    @app.get("/meetings/{meeting_id}", response_class=HTMLResponse)
    async def meeting(meeting_id: int, request: Request):
        try:
            snapshot = load_snapshot(directory, meeting_id)
        except FileNotFoundError as exc:
            item = entries().get(meeting_id)
            if item is None:
                raise HTTPException(404, "No local information for this meeting") from exc
            return page(request, "kp_pending_meeting.html", meeting=item)
        except (ValueError, OSError) as exc:
            raise HTTPException(503, "Local snapshot cannot be read") from exc
        if snapshot.body != BODY:
            raise HTTPException(404, "No King Philip information for this meeting")
        return render_snapshot(snapshot)

    @app.get("/search", response_class=HTMLResponse)
    async def search(request: Request, q: str = ""):
        term = q.strip().casefold()
        matches = [
            item
            for item in entries().values()
            if term
            and term
            in (
                f"{BODY} {item['day']} "
                + (item["snapshot"].summary_text if item["snapshot"] else "")
            ).casefold()
        ]
        matches.sort(key=lambda item: (item["day"], item["id"]), reverse=True)
        return page(request, "kp_search.html", q=q, matches=matches)

    @app.get("/corrections", response_class=HTMLResponse)
    async def corrections(request: Request, meeting: int | None = None):
        item = entries().get(meeting) if meeting is not None else None
        return page(request, "kp_corrections.html", meeting=item)

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8768)
    args = parser.parse_args()
    import uvicorn

    uvicorn.run(create_app(args.directory), host="127.0.0.1", port=args.port)
