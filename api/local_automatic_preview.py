"""Opt-in read-only preview app. Run only with the loopback-only CLI below."""

from __future__ import annotations

import argparse
import html
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from api.automatic_summary import (
    BASE,
    load_snapshot,
    preview_location,
    render_snapshot,
    snapshot_index,
)


def create_app(directory):
    directory = preview_location(directory)
    app = FastAPI(
        title="Private automatic-publication preview",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

    @app.middleware("http")
    async def private_response(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    @app.get("/", response_class=HTMLResponse)
    async def index():
        items = "".join(
            f'<li><a href="/meetings/{s.meeting_id}">{html.escape(s.body)} · '
            f"{s.meeting_date}</a></li>"
            for s in snapshot_index(directory)
        )
        return f"<h1>Private automatic-publication preview</h1><ul>{items}</ul>"

    @app.get("/meetings/{meeting_id}", response_class=HTMLResponse)
    async def meeting(meeting_id: int):
        try:
            snapshot = load_snapshot(directory, meeting_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, "No local summary for this meeting") from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(503, "Local snapshot cannot be read") from exc
        return render_snapshot(snapshot)

    @app.get("/search", response_class=HTMLResponse)
    async def search(q: str = ""):
        term = q.strip().casefold()
        matches = [
            s
            for s in snapshot_index(directory)
            if term and term in f"{s.body} {s.meeting_date} {s.summary_text}".casefold()
        ]
        links = "".join(
            f'<li><a href="/meetings/{s.meeting_id}">{html.escape(s.body)} · '
            f"{s.meeting_date}</a></li>"
            for s in matches
        )
        return (
            "<h1>Search local summaries</h1><form><label>Search "
            f'<input name="q" value="{html.escape(q, quote=True)}"></label>'
            f"<button>Search</button></form><ul>{links}</ul>"
        )

    @app.get("/corrections", response_class=HTMLResponse)
    async def corrections():
        return "<h1>Private preview</h1><p>This local example collects no submissions.</p>"

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8768)
    args = parser.parse_args()
    import uvicorn

    uvicorn.run(create_app(args.directory), host="127.0.0.1", port=args.port)
