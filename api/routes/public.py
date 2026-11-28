"""api/routes/public.py — Public-facing HTML pages (no authentication required)."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from api.config import settings
from api.db import ReadOnlyDB, get_db_dep
from api.persistent_public_records import load_persisted_public_record, public_history
from api.public_record_sources import load_official_recordings
from api.public_records import load_public_record
from api.rendering import render_safe_markdown, safe_source_url

router = APIRouter(default_response_class=HTMLResponse)

_templates = Jinja2Templates(directory=str(Path(__file__).parent.parent / "templates"))
_templates.env.filters["md_to_html"] = render_safe_markdown
_templates.env.filters["safe_source_url"] = safe_source_url


# ---------------------------------------------------------------------------
# Home
# ---------------------------------------------------------------------------


@router.get("/")
def home(request: Request, db: ReadOnlyDB = Depends(get_db_dep)):
    """List all visible governing bodies with document counts."""
    rows = db.fetchall(
        """
        SELECT b.slug AS body_slug, b.display_name,
               COUNT(d.id) AS doc_count, MAX(m.meeting_date) AS latest_date
        FROM bodies b
        LEFT JOIN meetings m ON m.body_slug = b.slug
        LEFT JOIN documents d ON d.meeting_id = m.id
        WHERE b.visible = 1
        GROUP BY b.slug
        HAVING COUNT(m.id) > 0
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
def body_page(slug: str, request: Request, db: ReadOnlyDB = Depends(get_db_dep)):
    """Meeting list for a single governing body."""
    meetings = db.fetchall(
        """
        SELECT m.id, m.body_slug, m.meeting_date, COUNT(d.id) AS doc_count
        FROM meetings m
        LEFT JOIN documents d ON d.meeting_id = m.id
        WHERE m.body_slug = ?
        GROUP BY m.id
        ORDER BY m.meeting_date DESC
        LIMIT 200
        """,
        (slug,),
    )
    if not meetings:
        raise HTTPException(status_code=404, detail=f"No meetings found for '{slug}'.")

    return _templates.TemplateResponse(request, "body.html", {"slug": slug, "meetings": meetings})


# ---------------------------------------------------------------------------
# Meeting detail
# ---------------------------------------------------------------------------


@router.get("/meetings/{meeting_id}")
def meeting_page(meeting_id: int, request: Request, db: ReadOnlyDB = Depends(get_db_dep)):
    """Official documents and explicitly published records for a meeting."""
    meeting = db.fetchone("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found.")

    persisted_record, persisted_status = load_persisted_public_record(db, meeting_id)
    public_record = (
        load_public_record(db, meeting_id)
        if (
            persisted_status == "persistent-storage-unavailable"
            and settings.environment == "local"
            and settings.local_public_record_demo
        )
        else None
    )
    record = (
        persisted_record
        if persisted_record is not None
        else (public_record.record if public_record else None)
    )
    docs = db.fetchall(
        "SELECT id, doc_type, title, source_url, document_format FROM documents "
        "WHERE meeting_id = ? ORDER BY doc_type, id",
        (meeting_id,),
    )
    agenda_links = []
    for doc in docs:
        kind = doc["doc_type"].lower()
        title = (doc["title"] or "").lower()
        # The King Philip importer stores both agenda and minutes PDFs as meeting packets.
        is_agenda_packet = (
            kind == "meeting packet"
            and re.search(r"\bagenda\b", title)
            and not re.search(r"\bminutes\b", title)
        )
        if kind == "agenda" or is_agenda_packet:
            url = safe_source_url(doc["source_url"])
            if url and url not in agenda_links:
                agenda_links.append(url)
    body_url = f"/bodies/{quote(meeting['body_slug'], safe='')}"
    if record is not None:
        response = _templates.TemplateResponse(
            request,
            "public_meeting.html",
            {
                "meeting": meeting,
                "record": record,
                "body_url": body_url,
                "agenda_links": agenda_links,
                "contact_email": settings.corrections_email,
            },
        )
        response.headers["X-Public-Record-Status"] = (
            persisted_status if persisted_record else public_record.status
        )
        return response

    public_record_status = persisted_status if public_record is None else public_record.status
    history = public_history(db, meeting_id)

    response = _templates.TemplateResponse(
        request,
        "meeting.html",
        {
            "meeting": meeting,
            "docs": docs,
            "agenda_links": agenda_links,
            "recordings": load_official_recordings(db, meeting_id),
            "history": history,
            "body_url": body_url,
            "public_record_status": public_record_status,
        },
    )
    response.headers["X-Public-Record-Status"] = public_record_status
    return response


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


@router.get("/search")
def search(request: Request, q: str = Query(default=""), db: ReadOnlyDB = Depends(get_db_dep)):
    """Search official metadata and only currently eligible published text."""
    results = []
    term = q.strip().casefold()
    if term:
        rows = db.fetchall(
            "SELECT body_slug, doc_type, meeting_date, title, source_url, meeting_id "
            "FROM documents UNION ALL "
            "SELECT m.body_slug, 'Meeting', m.meeting_date, m.body_slug || ' meeting', NULL, m.id "
            "FROM meetings m WHERE NOT EXISTS (SELECT 1 FROM documents d WHERE d.meeting_id=m.id) "
            "ORDER BY meeting_date DESC"
        )
        eligibility = {}
        for row in rows:
            if row["source_url"] is not None and not safe_source_url(row["source_url"]):
                continue
            mid = row["meeting_id"]
            if mid not in eligibility:
                eligibility[mid] = load_persisted_public_record(db, mid) if mid else (None, "")
            record, status = eligibility[mid]
            # Index exactly the publicly rendered content, never provenance or review notes.
            text = ""
            if record:
                parts = [record["headline"], record["overview"], record["basis"]]
                parts += [
                    part
                    for item in record["meeting_updates"] + record["agenda_items"]
                    for part in (item["title"], item["detail"])
                ]
                parts += [
                    part
                    for outcome in record["outcomes"]
                    for part in [outcome["detail"], *[i["statement"] for i in outcome["items"]]]
                ]
                parts += record["topics"] + record["caveats"]
                text = " ".join(parts)
            metadata = " ".join(
                str(row[k] or "") for k in ("title", "body_slug", "meeting_date", "doc_type")
            )
            if term in metadata.casefold() or (text and term in text.casefold()):
                results.append(
                    {
                        **row,
                        "body_url": f"/bodies/{quote(row['body_slug'], safe='')}",
                        "published_snippet": text[:200],
                        "withdrawn": status == "persistent-record-withdrawn",
                    }
                )
                if len(results) == 50:
                    break

    return _templates.TemplateResponse(request, "search.html", {"q": q, "results": results})


@router.get("/corrections")
def corrections(request: Request, meeting: int | None = Query(default=None)):
    """Explain the correction process without accepting or storing submissions."""
    return _templates.TemplateResponse(
        request,
        "corrections.html",
        {"meeting_id": meeting, "contact_email": settings.corrections_email},
    )
