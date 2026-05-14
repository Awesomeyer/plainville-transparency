"""api/routes/public.py — Public-facing HTML pages (no authentication required)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import markdown as _markdown
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from api.db import get_db_dep
from pipeline.db import DB

router = APIRouter(default_response_class=HTMLResponse)

_templates = Jinja2Templates(directory=str(Path(__file__).parent.parent / "templates"))
_templates.env.filters["md_to_html"] = lambda text: _markdown.markdown(text or "")


# ---------------------------------------------------------------------------
# Home
# ---------------------------------------------------------------------------


@router.get("/")
def home(request: Request, db: DB = Depends(get_db_dep)):
    """List all visible governing bodies with document counts."""
    rows = db.fetchall(
        """
        SELECT b.slug AS body_slug, b.display_name,
               COUNT(d.id) AS doc_count, MAX(d.meeting_date) AS latest_date
        FROM bodies b
        LEFT JOIN documents d ON d.body_slug = b.slug
        WHERE b.visible = 1
        GROUP BY b.slug
        HAVING doc_count > 0
        ORDER BY b.slug
        """
    )
    bodies = [{**r, "url": f"/bodies/{quote(r['body_slug'], safe='')}"} for r in rows]
    return _templates.TemplateResponse(request, "index.html", {"bodies": bodies})


# ---------------------------------------------------------------------------
# Game
# ---------------------------------------------------------------------------


@router.get("/game")
def game_page(request: Request):
    """Standalone dice-toss game for sharing with a friend."""
    return _templates.TemplateResponse(request, "game.html", {"request": request})


# ---------------------------------------------------------------------------
# Body (governing body)
# ---------------------------------------------------------------------------


@router.get("/bodies/{slug}")
def body_page(slug: str, request: Request, db: DB = Depends(get_db_dep)):
    """Meeting list for a single governing body."""
    meetings = db.fetchall(
        """
        SELECT m.id, m.body_slug, m.meeting_date, COUNT(d.id) AS doc_count
        FROM meetings m
        LEFT JOIN documents d ON d.meeting_id = m.id
        WHERE m.body_slug = ?
        GROUP BY m.id
        HAVING doc_count > 0
        ORDER BY m.meeting_date DESC
        LIMIT 200
        """,
        (slug,),
    )
    if not meetings:
        raise HTTPException(status_code=404, detail=f"No meetings found for '{slug}'.")

    return _templates.TemplateResponse(
        request, "body.html", {"slug": slug, "meetings": meetings}
    )


# ---------------------------------------------------------------------------
# Meeting detail
# ---------------------------------------------------------------------------


@router.get("/meetings/{meeting_id}")
def meeting_page(meeting_id: int, request: Request, db: DB = Depends(get_db_dep)):
    """Documents and AI summary for a single meeting."""
    meeting = db.fetchone("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found.")

    docs = db.fetchall(
        """
        SELECT d.id, d.doc_type, d.title, d.source_url, d.document_format,
               s.summary_text
        FROM documents d
        LEFT JOIN summaries s ON s.document_id = d.id
        WHERE d.meeting_id = ?
        ORDER BY d.doc_type
        """,
        (meeting_id,),
    )

    # Prefer Minutes summary (most informative); fall back to any summary
    summary_doc = next(
        (d for d in docs if d.get("summary_text") and d["doc_type"] == "Minutes"), None
    ) or next((d for d in docs if d.get("summary_text")), None)
    summary = summary_doc["summary_text"] if summary_doc else None

    body_url = f"/bodies/{quote(meeting['body_slug'], safe='')}"
    return _templates.TemplateResponse(
        request,
        "meeting.html",
        {"meeting": meeting, "docs": docs, "summary": summary, "body_url": body_url},
    )


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


@router.get("/search")
def search(request: Request, q: str = Query(default=""), db: DB = Depends(get_db_dep)):
    """Full-text search over document titles and AI summaries."""
    results = []
    if q.strip():
        pattern = f"%{q.strip()}%"
        rows = db.fetchall(
            """
            SELECT d.body_slug, d.doc_type, d.meeting_date,
                   d.title, d.source_url, d.meeting_id, s.summary_text
            FROM documents d
            LEFT JOIN summaries s ON s.document_id = d.id
            WHERE (lower(d.title) LIKE lower(?) OR lower(s.summary_text) LIKE lower(?))
            ORDER BY d.meeting_date DESC
            LIMIT 50
            """,
            (pattern, pattern),
        )
        results = [
            {**r, "body_url": f"/bodies/{quote(r['body_slug'], safe='')}"}
            for r in rows
        ]

    return _templates.TemplateResponse(
        request, "search.html", {"q": q, "results": results}
    )
