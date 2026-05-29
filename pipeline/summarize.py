"""
pipeline/summarize.py — AI-powered meeting document summarization.

Reads unsummarized documents from the documents table, fetches their content,
calls Gemini 2.5 Flash to generate a plain-language summary, and stores the
result in the summaries table.

Usage:
    python -m pipeline.summarize
    python -m pipeline.summarize --body "Select Board" --limit 5
    python -m pipeline.summarize --dry-run
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time

import requests
from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from pipeline.db import DB, get_db

load_dotenv(override=True)

logger = logging.getLogger(__name__)

_GEMINI_MODEL = "gemini-2.5-flash"
_MAX_CONTENT_CHARS = 40_000  # ~10K tokens of document text
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "You are a civic transparency assistant for the town of Plainville, MA. "
    "You summarize government meeting documents (agendas, minutes, and reports) "
    "to help residents quickly understand what their local government discussed "
    "and decided.\n\n"
    "Your summaries must:\n"
    "- Begin with one sentence identifying the body, document type, and date.\n"
    "- Follow with 3-8 bullet points covering key topics, decisions, votes, "
    "public comments noted, and action items assigned.\n"
    "- Use plain language accessible to all residents — no legalese.\n"
    "- Note any significant budget figures, zoning changes, or policy shifts.\n"
    "- Omit procedural boilerplate: roll call, pledge, routine approvals, "
    "adjournment time.\n\n"
    "Do not add commentary, opinions, or information not present in the document."
)

# ---------------------------------------------------------------------------
# Content extraction
# ---------------------------------------------------------------------------


def _extract_docx_bytes(data: bytes) -> str | None:
    try:
        import io

        from docx import Document

        doc = Document(io.BytesIO(data))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    except Exception as exc:
        logger.warning("DOCX extraction failed: %s", exc)
        return None


def _extract_html_bytes(data: bytes) -> str | None:
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(data, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer"]):
            tag.decompose()
        return soup.get_text(separator="\n", strip=True)
    except Exception as exc:
        logger.warning("HTML extraction failed: %s", exc)
        return None


def _download_document(url: str, session: requests.Session) -> requests.Response:
    try:
        resp = session.get(url, timeout=60)
        resp.raise_for_status()
        return resp
    except Exception:
        if "go.boarddocs.com/" not in url:
            raise
        fallback_url = url.replace("https://go.boarddocs.com/", "https://www.boarddocs.com/", 1)
        resp = session.get(fallback_url, timeout=60)
        resp.raise_for_status()
        return resp


def get_document_content(doc: dict, session: requests.Session) -> tuple[str | bytes | None, str]:
    """
    Return (content, media_type) where media_type is one of:
        "text"            — plain text (pre-scraped or extracted from HTML/DOCX)
        "application/pdf" — raw PDF bytes sent directly to Gemini
        ""                — no usable content found

    All PDFs are sent as raw bytes; Gemini reads layout and tables natively.
    King Philip packets in particular benefit from this — pypdf struggles with
    their mixed encoding.
    """
    # 1. Pre-extracted text (BoardDocs HTML agendas store this at scrape time)
    if doc.get("content_text"):
        return doc["content_text"], "text"

    url = doc.get("source_url")
    if not url:
        return None, ""

    fmt = doc.get("document_format", "unknown")

    try:
        resp = _download_document(url, session)
        ct = resp.headers.get("content-type", "").lower()

        if fmt == "html" or "html" in ct or "text/plain" in ct:
            text = _extract_html_bytes(resp.content)
            return (text, "text") if text else (None, "")

        if fmt == "docx" or "wordprocessingml" in ct or "officedocument" in ct:
            text = _extract_docx_bytes(resp.content)
            return (text, "text") if text else (None, "")

        # PDF (text_pdf or unknown) — send raw bytes
        return resp.content, "application/pdf"

    except Exception as exc:
        logger.warning("Download failed for %s: %s", url, exc)

    return None, ""


# ---------------------------------------------------------------------------
# Gemini API call
# ---------------------------------------------------------------------------


def summarize_document(
    client: genai.Client,
    doc: dict,
    content: str | bytes,
    media_type: str,
) -> dict:
    """
    Call Gemini to summarize *content* for *doc*.

    Returns a dict with keys: summary_text, model_used, input_tokens, output_tokens.
    Retries up to 4 times on 503 ServerError with exponential back-off (15s, 30s, 60s).
    """
    meta = (
        f"Document type: {doc.get('doc_type', 'Unknown')}\n"
        f"Governing body: {doc.get('body_slug', 'Unknown')}\n"
        f"Meeting date: {doc.get('meeting_date', 'Unknown')}\n"
        f"Title: {doc.get('title') or 'Untitled'}"
    )

    # King Philip packets combine the current agenda, draft prior minutes, and
    # supporting exhibits into a single PDF. The structured prompt below tells
    # Gemini to separate these sections explicitly so readers can navigate them.
    if doc.get("body_slug") == "King Philip School Committee":
        meta += (
            "\n\nNote: This is a King Philip Regional School Committee meeting "
            "packet. It typically contains three parts: (1) the agenda for the "
            "meeting date above, (2) draft minutes from the previous meeting, and "
            "(3) supporting materials such as budget documents, reports, quotes, "
            "and presentations.\n\n"
            "Structure your summary using these markdown section headers:\n\n"
            "## AGENDA ([meeting date])\n"
            "- List each numbered agenda item briefly. Include procedural items "
            "(Call to Order, Roll Call, Recognitions, Public Comment) — do not "
            "skip them. Residents want to see the full agenda as posted.\n\n"
            "## DRAFT MINUTES ([actual date of the prior meeting])\n"
            "*(These are unconfirmed draft minutes, not yet officially approved.)*\n"
            "- Bullet points summarizing what was discussed and decided.\n\n"
            "## SUPPORTING MATERIALS\n"
            "- Bullet points summarizing key exhibits: budget documents, school "
            "reports, vendor quotes, presentations, etc.\n\n"
            "Include only the sections that are actually present in the document. "
            "For the draft minutes header, identify the actual prior meeting date "
            "from the document and use it in the heading."
        )

    if media_type == "application/pdf":
        contents: object = [
            meta + "\n\nPlease summarize this document:",
            genai_types.Part.from_bytes(data=content, mime_type="application/pdf"),
        ]
    else:
        contents = meta + "\n\n--- DOCUMENT TEXT ---\n" + content[:_MAX_CONTENT_CHARS]  # type: ignore[index]

    max_retries = 4
    response = None
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=_GEMINI_MODEL,
                contents=contents,
                config=genai_types.GenerateContentConfig(
                    system_instruction=_SYSTEM_PROMPT,
                ),
            )
            break
        except genai_errors.ServerError:
            if attempt == max_retries - 1:
                raise
            wait = 15 * (2**attempt)  # 15s, 30s, 60s
            logger.warning(
                "  503 from Gemini (attempt %d/%d); retrying in %ds",
                attempt + 1,
                max_retries,
                wait,
            )
            time.sleep(wait)

    assert response is not None
    usage = response.usage_metadata
    return {
        "summary_text": response.text,
        "model_used": _GEMINI_MODEL,
        "input_tokens": usage.prompt_token_count or 0,
        "output_tokens": usage.candidates_token_count or 0,
    }


# ---------------------------------------------------------------------------
# Database write
# ---------------------------------------------------------------------------


def _insert_summary(db: DB, doc_id: int, doc: dict, result: dict) -> int:
    cur = db.execute(
        """
        INSERT INTO summaries
            (document_id, body_slug, meeting_date,
             summary_text, model_used, input_tokens, output_tokens)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            doc_id,
            doc.get("body_slug"),
            doc.get("meeting_date"),
            result["summary_text"],
            result["model_used"],
            result["input_tokens"],
            result["output_tokens"],
        ),
    )
    db.execute("UPDATE documents SET summarized = 1 WHERE id = ?", (doc_id,))
    db.commit()
    return cur.lastrowid


# ---------------------------------------------------------------------------
# Main summarization loop
# ---------------------------------------------------------------------------


def _load_candidate_documents(
    db: DB,
    *,
    body_slug: str | None = None,
    limit: int = 10,
    fetched_within_days: int | None = 2,
) -> list[dict]:
    filters = [
        "d.summarized = 0",
        "d.doc_type IN ('Agenda', 'Minutes', 'Meeting Packet')",
    ]
    params: list = []

    if fetched_within_days is not None:
        filters.append("d.fetched_at >= datetime('now', ?)")
        params.append(f"-{fetched_within_days} days")

    if body_slug:
        filters.append("d.body_slug = ?")
        params.append(body_slug)

    where_clause = " AND ".join(filters)
    sql = f"SELECT d.* FROM documents d WHERE {where_clause} ORDER BY d.meeting_date DESC LIMIT ?"
    params.append(limit)
    return db.fetchall(sql, tuple(params))


def run_summarizer(
    db: DB,
    *,
    body_slug: str | None = None,
    limit: int = 10,
    dry_run: bool = False,
    fetched_within_days: int | None = 2,
) -> None:
    if dry_run:
        docs = _load_candidate_documents(
            db,
            body_slug=body_slug,
            limit=limit,
            fetched_within_days=fetched_within_days,
        )
        logger.info("Found %d unsummarized document(s)", len(docs))
        for doc in docs:
            label = (
                f"[{doc.get('body_slug')} | {doc.get('meeting_date')} | "
                f"{doc.get('doc_type')}] {doc.get('title') or ''}"
            )
            logger.info("Processing doc %d: %s", doc["id"], label)
            logger.info("  [dry-run] would summarize")
        print(f"Summarization complete - {len(docs)} would summarize, 0 skipped, 0 error(s)")
        return

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        logger.error("GEMINI_API_KEY not set — cannot summarize")
        sys.exit(1)

    client = genai.Client(
        api_key=api_key,
        http_options=genai_types.HttpOptions(timeout=120_000),
    )
    http = requests.Session()
    http.headers["User-Agent"] = _USER_AGENT

    filters = [
        "d.summarized = 0",
        "d.doc_type IN ('Agenda', 'Minutes', 'Meeting Packet')",
    ]
    params: list = []

    if fetched_within_days is not None:
        filters.append("d.fetched_at >= datetime('now', ?)")
        params.append(f"-{fetched_within_days} days")

    if body_slug:
        filters.append("d.body_slug = ?")
        params.append(body_slug)

    where_clause = " AND ".join(filters)
    sql = f"SELECT d.* FROM documents d WHERE {where_clause} ORDER BY d.meeting_date DESC LIMIT ?"
    params.append(limit)

    docs = db.fetchall(sql, tuple(params))
    logger.info("Found %d unsummarized document(s)", len(docs))

    success = errors = skipped = 0

    for doc in docs:
        doc_id = doc["id"]
        label = (
            f"[{doc.get('body_slug')} | {doc.get('meeting_date')} | "
            f"{doc.get('doc_type')}] {doc.get('title') or ''}"
        )
        logger.info("Processing doc %d: %s", doc_id, label)

        if dry_run:
            logger.info("  [dry-run] would summarize")
            success += 1
            continue

        content, media_type = get_document_content(doc, http)
        if not content:
            logger.warning("  No usable content found — skipping")
            skipped += 1
            continue
        if media_type == "text" and len(str(content).strip()) < 100:
            logger.warning("  Content too short — skipping")
            skipped += 1
            continue

        try:
            result = summarize_document(client, doc, content, media_type)
            _insert_summary(db, doc_id, doc, result)
            logger.info(
                "  Done. tokens: %d in / %d out",
                result["input_tokens"],
                result["output_tokens"],
            )
            success += 1
        except Exception as exc:
            logger.error("  Error for doc %d: %s", doc_id, exc)
            errors += 1

    print(f"Summarization complete — {success} summarized, {skipped} skipped, {errors} error(s)")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Summarize Plainville meeting documents with Gemini",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--body", metavar="SLUG", help="Restrict to this body slug")
    p.add_argument("--limit", type=int, default=10, help="Max documents to process per run")
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Show which documents would be summarized without calling Gemini",
    )
    p.add_argument(
        "--all",
        action="store_true",
        help="Summarize all unsummarized documents, not just recently fetched ones",
    )
    p.add_argument(
        "--fetched-within-days",
        type=int,
        default=2,
        metavar="N",
        help="Only summarize documents fetched within the last N days (ignored with --all)",
    )
    p.add_argument("--db-path", default="plainville.db", help="SQLite DB file path")
    p.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return p


def main() -> None:
    args = _build_parser().parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)-8s %(message)s",
        datefmt="%H:%M:%S",
    )

    db = get_db(args.db_path)
    try:
        run_summarizer(
            db,
            body_slug=args.body,
            limit=args.limit,
            dry_run=args.dry_run,
            fetched_within_days=None if args.all else args.fetched_within_days,
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
