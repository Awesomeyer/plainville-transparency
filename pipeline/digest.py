"""
pipeline/digest.py — Weekly digest email and KP Policy Subcommittee alert.

Two entry points:

  send_weekly_digest(db, config)
    Collects all AI summaries created in the past 7 days, formats them into
    a plain-English HTML email grouped by governing body, and sends via Gmail.
    Does nothing if there are no new summaries.

  check_kp_alert(db, config)
    Looks for unalerted King Philip Policy Subcommittee documents with a
    meeting date within the next 7 days and fires an immediate email alert.
    KP posts Policy Subcommittee agendas with as little as 2-day notice, so
    this runs daily rather than weekly.

Usage:
    python -m pipeline.digest                # run both
    python -m pipeline.digest --digest-only  # weekly digest only
    python -m pipeline.digest --alert-only   # KP alert check only
    python -m pipeline.digest --dry-run      # preview without sending
"""

from __future__ import annotations

import argparse
import html
import logging
import os
import re
import smtplib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from dotenv import load_dotenv

from pipeline.db import DB, get_db

load_dotenv(override=True)

logger = logging.getLogger(__name__)

_BUDGET_TERMS = (
    "budget",
    "finance",
    "fund",
    "tuition",
    "shortfall",
    "transfer",
    "assessment",
    "debt service",
)

# Body slug for KP Policy Subcommittee alert filtering
_KP_BODY_SLUG = "King Philip School Committee"
# Title substring that identifies Policy Subcommittee documents
_POLICY_KEYWORD = "policy"
# How many days ahead to watch for KP Policy meetings
_ALERT_LOOKAHEAD_DAYS = 7
_DIGEST_BODY_SLUGS = (
    "King Philip School Committee",
    "Plainville School Committee",
    "Select Board",
    "Planning Board",
)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass
class EmailConfig:
    gmail_user: str
    gmail_app_password: str
    alert_email: str

    @classmethod
    def from_env(cls) -> EmailConfig:
        user = os.environ.get("GMAIL_USER", "")
        password = os.environ.get("GMAIL_APP_PASSWORD", "")
        recipient = os.environ.get("ALERT_EMAIL", user)
        if not user or not password:
            raise ValueError("GMAIL_USER and GMAIL_APP_PASSWORD must be set in environment")
        return cls(gmail_user=user, gmail_app_password=password, alert_email=recipient)


@dataclass
class DigestPreview:
    subject: str
    html: str
    summary_count: int
    body_count: int
    summary_ids: tuple[int, ...] = ()
    video_count: int = 0
    video_ids: tuple[int, ...] = ()


# ---------------------------------------------------------------------------
# SMTP helper
# ---------------------------------------------------------------------------


def _send_email(config: EmailConfig, subject: str, html: str, text: str = "") -> None:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = config.gmail_user
    msg["To"] = config.alert_email

    if text:
        msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))

    with smtplib.SMTP("smtp.gmail.com", 587) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.login(config.gmail_user, config.gmail_app_password)
        smtp.sendmail(config.gmail_user, config.alert_email, msg.as_string())

    logger.info("Email sent: %s → %s", subject[:60], config.alert_email)


# ---------------------------------------------------------------------------
# HTML formatting helpers
# ---------------------------------------------------------------------------

_HTML_HEADER = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  body { font-family: Georgia, serif; max-width: 700px; margin: 0 auto;
          padding: 24px; color: #222; line-height: 1.6; }
  h1   { font-size: 1.4em; border-bottom: 2px solid #c00; padding-bottom: 6px; }
  h2   { font-size: 1.1em; color: #c00; margin-top: 2em; margin-bottom: 4px; }
  h3   { font-size: 1em; margin: 1em 0 2px; }
  p    { margin: 0 0 0.6em; }
  ul   { margin: 0 0 0.8em 1.2em; padding: 0; }
  li   { margin-bottom: 4px; }
  .meta { font-size: 0.85em; color: #666; margin-bottom: 6px; }
  .summary { background: #f9f9f9; border-left: 3px solid #ddd;
              padding: 10px 14px; margin-bottom: 1.2em; }
  hr   { border: none; border-top: 1px solid #ddd; margin: 2em 0; }
  .footer { font-size: 0.8em; color: #999; margin-top: 3em; }
</style>
</head>
<body>
"""

_HTML_FOOTER = """\
<hr>
<p class="footer">
  Plainville Transparency Project &mdash; unsubscribe by replying with "unsubscribe".
</p>
</body>
</html>
"""


def _render_summary_block(row: dict) -> str:
    """Render one summary as an HTML block."""
    doc_type = row.get("doc_type", "Document")
    meeting_date = row.get("meeting_date", "Unknown date")
    title = row.get("title") or doc_type
    summary_md = row.get("summary_text", "")
    source_url = row.get("source_url", "")

    # Convert summary markdown to basic HTML (bullets, headers, and bold only)
    html_lines = []
    in_list = False
    for line in summary_md.splitlines():
        stripped = line.strip()
        if not stripped:
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            continue
        if stripped.startswith("## "):
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            html_lines.append(f"<p><strong>{_render_inline_markdown(stripped[3:])}</strong></p>")
        elif stripped.startswith("- ") or stripped.startswith("* "):
            if not in_list:
                html_lines.append("<ul>")
                in_list = True
            html_lines.append(f"<li>{_render_inline_markdown(stripped[2:])}</li>")
        else:
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            html_lines.append(f"<p>{_render_inline_markdown(stripped)}</p>")
    if in_list:
        html_lines.append("</ul>")

    link = f' &mdash; <a href="{source_url}">source</a>' if source_url else ""
    return (
        f"<h3>{meeting_date} &mdash; {doc_type}</h3>\n"
        f'<p class="meta">{title}{link}</p>\n'
        f'<div class="summary">\n{"".join(html_lines)}\n</div>\n'
    )


def _render_inline_markdown(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)


def _is_upcoming(row: dict) -> bool:
    meeting_date = row.get("meeting_date")
    return bool(meeting_date and meeting_date >= date.today().isoformat())


def _is_budget_related(row: dict) -> bool:
    haystack = " ".join(
        str(row.get(key) or "") for key in ("body_slug", "title", "summary_text")
    ).lower()
    return any(term in haystack for term in _BUDGET_TERMS)


def _render_digest_item(row: dict) -> str:
    body_slug = row.get("body_slug", "Unknown body")
    meeting_date = row.get("meeting_date", "Unknown date")
    doc_type = row.get("doc_type", "Document")
    title = row.get("title") or doc_type
    source_url = row.get("source_url")
    link = f' <a href="{source_url}">source</a>' if source_url else ""
    return f"<li><strong>{body_slug}</strong> - {meeting_date} {doc_type}: {title}{link}</li>\n"


def _render_video_item(row: dict, early_read_html: str | None = None) -> str:
    body_slug = html.escape(row.get("body_slug") or "Unknown body")
    meeting_date = row.get("meeting_date") or "Unknown date"
    title = html.escape(row.get("title") or "Meeting video")
    source_url = html.escape(row.get("source_url") or "")
    link = f' <a href="{source_url}">video</a>' if source_url else ""
    early_read = f"\n{early_read_html}" if early_read_html else ""
    return f"<li><strong>{body_slug}</strong> - {meeting_date}: {title}{link}{early_read}</li>\n"


def _select_board_note(db: DB) -> str | None:
    doc_count = db.fetchone(
        "SELECT COUNT(*) AS count FROM documents WHERE body_slug = ?",
        ("Select Board",),
    )
    latest_check = db.fetchone(
        """
        SELECT status, documents_found
        FROM source_check_runs
        WHERE body_slug = ?
        ORDER BY datetime(started_at) DESC, id DESC
        LIMIT 1
        """,
        ("Select Board",),
    )
    if (
        doc_count
        and int(doc_count["count"] or 0) == 0
        and latest_check
        and latest_check["status"] == "success"
    ):
        return (
            "Select Board source was reachable, but no recent body-specific documents were found."
        )
    return None


# ---------------------------------------------------------------------------
# Weekly digest
# ---------------------------------------------------------------------------


def build_weekly_digest_preview(
    db: DB,
    *,
    video_early_reads: Mapping[int, str] | None = None,
) -> DigestPreview | None:
    placeholders = ",".join("?" for _ in _DIGEST_BODY_SLUGS)
    rows = db.fetchall(
        f"""
        SELECT s.id AS summary_id, s.summary_text, s.created_at,
               d.body_slug, d.meeting_date, d.doc_type, d.title, d.source_url
        FROM summaries s
        JOIN documents d ON d.id = s.document_id
        WHERE s.digest_sent_at IS NULL
          AND d.body_slug IN ({placeholders})
        ORDER BY d.body_slug, d.meeting_date DESC
        """,
        _DIGEST_BODY_SLUGS,
    )

    videos = db.fetchall(
        """
        SELECT id, body_slug, meeting_date, title, source_url, first_seen_at,
               video_provider, provider_id
        FROM meeting_videos
        WHERE baseline_seen = 0
          AND digest_sent_at IS NULL
        ORDER BY COALESCE(meeting_date, '') DESC, title
        """,
    )

    if not rows and not videos:
        logger.info("No unsent summaries or videos - skipping digest")
        return None

    # Group by body_slug
    bodies: dict[str, list[dict]] = {}
    for row in rows:
        bodies.setdefault(row["body_slug"], []).append(row)

    today = date.today()
    week_start = (today - timedelta(days=6)).strftime("%B %d").replace(" 0", " ")
    week_end = today.strftime("%B %d, %Y").replace(" 0", " ")
    subject = f"Plainville Transparency Digest — {week_start}–{week_end}"

    # Build HTML body
    html_parts = [_HTML_HEADER]
    html_parts.append(f"<h1>{subject}</h1>\n")
    upcoming_rows = [row for row in rows if _is_upcoming(row)]
    recent_rows = [row for row in rows if not _is_upcoming(row)]
    budget_rows = [row for row in rows if _is_budget_related(row)]
    select_board_note = _select_board_note(db)

    html_parts.append("<h2>At a Glance</h2>\n")
    html_parts.append("<ul>\n")
    if rows:
        html_parts.append(
            f"<li>{len(rows)} new summaries from {len(bodies)} governing "
            f"{'body' if len(bodies) == 1 else 'bodies'}.</li>\n"
        )
    if videos:
        html_parts.append(
            f"<li>{len(videos)} new meeting {'video' if len(videos) == 1 else 'videos'}.</li>\n"
        )
    html_parts.append(
        f"<li>{len(upcoming_rows)} upcoming "
        f"{'item' if len(upcoming_rows) == 1 else 'items'}.</li>\n"
    )
    if budget_rows:
        html_parts.append(
            f"<li>{len(budget_rows)} budget or finance-related "
            f"{'item' if len(budget_rows) == 1 else 'items'}.</li>\n"
        )
    if select_board_note:
        html_parts.append(f"<li>{select_board_note}</li>\n")
    html_parts.append("</ul>\n")

    html_parts.append("<h2>Upcoming</h2>\n")
    if upcoming_rows:
        html_parts.append("<ul>\n")
        for row in sorted(upcoming_rows, key=lambda r: r.get("meeting_date") or ""):
            html_parts.append(_render_digest_item(row))
        html_parts.append("</ul>\n")
    else:
        html_parts.append("<p>No upcoming items in this digest.</p>\n")

    html_parts.append("<h2>Recent Updates</h2>\n")
    if recent_rows:
        html_parts.append("<ul>\n")
        for row in sorted(
            recent_rows,
            key=lambda r: (r.get("meeting_date") or "", r.get("body_slug") or ""),
            reverse=True,
        ):
            html_parts.append(_render_digest_item(row))
        html_parts.append("</ul>\n")
    else:
        html_parts.append("<p>No recent past-meeting items in this digest.</p>\n")

    if videos:
        html_parts.append("<h2>New Meeting Videos</h2>\n")
        html_parts.append("<ul>\n")
        for row in videos:
            early_read_html = (video_early_reads or {}).get(int(row["id"]))
            html_parts.append(_render_video_item(row, early_read_html))
        html_parts.append("</ul>\n")

    if rows:
        html_parts.append("<h2>Full Details</h2>\n")

        for body_slug, body_rows in sorted(bodies.items()):
            html_parts.append(f"<h2>{body_slug}</h2>\n")
            for row in body_rows:
                html_parts.append(_render_summary_block(row))

    html_parts.append(_HTML_FOOTER)
    html = "".join(html_parts)
    return DigestPreview(
        subject=subject,
        html=html,
        summary_count=len(rows),
        body_count=len(bodies),
        summary_ids=tuple(int(row["summary_id"]) for row in rows),
        video_count=len(videos),
        video_ids=tuple(int(row["id"]) for row in videos),
    )


def send_weekly_digest(
    db: DB,
    config: EmailConfig,
    dry_run: bool = False,
    preview_html_path: str | None = None,
    early_read_generator: Callable[[dict], object | None] | None = None,
) -> None:
    """
    Send a digest of unsent summaries and videos, grouped by body.
    Silently skips if there are no unsent items.
    """
    preview = build_weekly_digest_preview(db)
    if preview is None:
        logger.info("No unsent summaries or videos - skipping digest")
        return

    video_early_reads: dict[int, str] = {}
    if not dry_run and preview.video_ids:
        placeholders = ",".join("?" for _ in preview.video_ids)
        videos = db.fetchall(
            "SELECT id, body_slug, meeting_date, title, source_url, video_provider, provider_id "
            f"FROM meeting_videos WHERE id IN ({placeholders})",
            preview.video_ids,
        )
        if early_read_generator is None:
            from pipeline.early_read import generate_kp_video_early_read

            early_read_generator = generate_kp_video_early_read
        for video in videos:
            if video["body_slug"] != _KP_BODY_SLUG:
                continue
            try:
                result = early_read_generator(video)
            except Exception:
                logger.exception(
                    "Automatic Early Read failed for video %s; sending video link without it",
                    video["id"],
                )
                continue
            if result is not None:
                video_early_reads[int(video["id"])] = str(result.html)
        if video_early_reads:
            preview = build_weekly_digest_preview(db, video_early_reads=video_early_reads)
            assert preview is not None

    logger.info(
        "Digest: %d summary/summaries and %d video(s) to include",
        preview.summary_count,
        preview.video_count,
    )

    if preview_html_path:
        path = Path(preview_html_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(preview.html, encoding="utf-8")
        logger.info("Digest HTML preview written: %s", path)

    if dry_run:
        logger.info(
            "[dry-run] Would send digest: %r (%d summaries, %d videos)",
            preview.subject,
            preview.summary_count,
            preview.video_count,
        )
        return

    _send_email(config, preview.subject, preview.html)
    if preview.summary_ids:
        placeholders = ",".join("?" for _ in preview.summary_ids)
        db.execute(
            f"UPDATE summaries SET digest_sent_at = datetime('now') WHERE id IN ({placeholders})",
            preview.summary_ids,
        )
    if preview.video_ids:
        placeholders = ",".join("?" for _ in preview.video_ids)
        db.execute(
            "UPDATE meeting_videos SET digest_sent_at = datetime('now') "
            f"WHERE id IN ({placeholders})",
            preview.video_ids,
        )
    if preview.summary_ids or preview.video_ids:
        db.commit()


# ---------------------------------------------------------------------------
# KP Policy Subcommittee alert
# ---------------------------------------------------------------------------


def check_kp_alert(db: DB, config: EmailConfig, dry_run: bool = False) -> None:
    """
    Find unalerted King Philip Policy Subcommittee documents with a meeting
    date within the next _ALERT_LOOKAHEAD_DAYS days and send an alert email.

    Marks each alerted document so subsequent runs skip it.
    """
    lookahead = (date.today() + timedelta(days=_ALERT_LOOKAHEAD_DAYS)).isoformat()

    docs = db.fetchall(
        """
        SELECT d.id, d.meeting_date, d.doc_type, d.title, d.source_url,
               s.summary_text
        FROM documents d
        LEFT JOIN summaries s ON s.document_id = d.id
        WHERE d.body_slug = ?
          AND lower(d.title) LIKE ?
          AND d.alerted = 0
          AND d.meeting_date >= date('now')
          AND d.meeting_date <= ?
        ORDER BY d.meeting_date
        """,
        (_KP_BODY_SLUG, f"%{_POLICY_KEYWORD}%", lookahead),
    )

    if not docs:
        logger.info(
            "No unalerted KP Policy Subcommittee meetings in the next %d days",
            _ALERT_LOOKAHEAD_DAYS,
        )
        return

    logger.info("KP alert: %d unalerted Policy Subcommittee document(s)", len(docs))

    for doc in docs:
        _send_kp_alert_email(config, doc, dry_run)
        if not dry_run:
            db.execute("UPDATE documents SET alerted = 1 WHERE id = ?", (doc["id"],))
            db.commit()


def _send_kp_alert_email(config: EmailConfig, doc: dict, dry_run: bool) -> None:
    meeting_date = doc.get("meeting_date", "Unknown date")
    title = doc.get("title") or "KP Policy Subcommittee Meeting"
    source_url = doc.get("source_url", "")
    summary = doc.get("summary_text")

    subject = f"KP Policy Subcommittee Meeting: {meeting_date}"

    source_line = f'<p><a href="{source_url}">View agenda</a></p>' if source_url else ""

    if summary:
        summary_lines = []
        in_list = False
        for line in summary.splitlines():
            stripped = line.strip()
            if not stripped:
                if in_list:
                    summary_lines.append("</ul>")
                    in_list = False
                continue
            if stripped.startswith("- ") or stripped.startswith("* "):
                if not in_list:
                    summary_lines.append("<ul>")
                    in_list = True
                summary_lines.append(f"<li>{stripped[2:]}</li>")
            else:
                if in_list:
                    summary_lines.append("</ul>")
                    in_list = False
                summary_lines.append(f"<p>{stripped}</p>")
        if in_list:
            summary_lines.append("</ul>")
        summary_html = (
            "<p><strong>Summary</strong></p>\n"
            f'<div class="summary">{"".join(summary_lines)}</div>\n'
        )
    else:
        summary_html = "<p><em>Summary not yet available — check back after the meeting.</em></p>\n"

    html = (
        _HTML_HEADER
        + "<h1>&#9888; KP Policy Subcommittee Meeting</h1>\n"
        + f"<p><strong>Date:</strong> {meeting_date}</p>\n"
        + f"<p><strong>Document:</strong> {title}</p>\n"
        + source_line
        + summary_html
        + _HTML_FOOTER
    )

    if dry_run:
        logger.info("[dry-run] Would send KP alert: %r for %s", subject, meeting_date)
        return

    _send_email(config, subject, html)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Send weekly digest and/or KP Policy Subcommittee alert emails.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--digest-only", action="store_true", help="Send weekly digest only")
    parser.add_argument("--alert-only", action="store_true", help="Check KP alert only")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview what would be sent without sending emails",
    )
    parser.add_argument(
        "--preview-html",
        metavar="PATH",
        help="Write the rendered weekly digest HTML to this file",
    )
    parser.add_argument("--db-path", default="plainville.db", help="SQLite DB file path")
    parser.add_argument(
        "--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"]
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)-8s %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.dry_run:
        config = EmailConfig(
            gmail_user="dry-run@example.invalid",
            gmail_app_password="dry-run",
            alert_email="dry-run@example.invalid",
        )
    else:
        try:
            config = EmailConfig.from_env()
        except ValueError as exc:
            logger.error("%s", exc)
            raise SystemExit(1) from exc

    run_digest = not args.alert_only
    run_alert = not args.digest_only

    db = get_db(args.db_path)
    try:
        if run_digest:
            send_weekly_digest(
                db,
                config,
                dry_run=args.dry_run,
                preview_html_path=args.preview_html,
            )
        if run_alert:
            check_kp_alert(db, config, dry_run=args.dry_run)
    finally:
        db.close()


if __name__ == "__main__":
    main()
