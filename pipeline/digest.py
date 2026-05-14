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
import logging
import os
import smtplib
from dataclasses import dataclass
from datetime import date, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from dotenv import load_dotenv

from pipeline.db import DB, get_db

load_dotenv(override=True)

logger = logging.getLogger(__name__)

# Body slug for KP Policy Subcommittee alert filtering
_KP_BODY_SLUG = "King Philip School Committee"
# Title substring that identifies Policy Subcommittee documents
_POLICY_KEYWORD = "policy"
# How many days ahead to watch for KP Policy meetings
_ALERT_LOOKAHEAD_DAYS = 7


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
  body {{ font-family: Georgia, serif; max-width: 700px; margin: 0 auto;
          padding: 24px; color: #222; line-height: 1.6; }}
  h1   {{ font-size: 1.4em; border-bottom: 2px solid #c00; padding-bottom: 6px; }}
  h2   {{ font-size: 1.1em; color: #c00; margin-top: 2em; margin-bottom: 4px; }}
  h3   {{ font-size: 1em; margin: 1em 0 2px; }}
  p    {{ margin: 0 0 0.6em; }}
  ul   {{ margin: 0 0 0.8em 1.2em; padding: 0; }}
  li   {{ margin-bottom: 4px; }}
  .meta {{ font-size: 0.85em; color: #666; margin-bottom: 6px; }}
  .summary {{ background: #f9f9f9; border-left: 3px solid #ddd;
              padding: 10px 14px; margin-bottom: 1.2em; }}
  hr   {{ border: none; border-top: 1px solid #ddd; margin: 2em 0; }}
  .footer {{ font-size: 0.8em; color: #999; margin-top: 3em; }}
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

    # Convert summary markdown to basic HTML (bullets and headers only)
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
            html_lines.append(f"<p><strong>{stripped[3:]}</strong></p>")
        elif stripped.startswith("- ") or stripped.startswith("* "):
            if not in_list:
                html_lines.append("<ul>")
                in_list = True
            html_lines.append(f"<li>{stripped[2:]}</li>")
        else:
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            html_lines.append(f"<p>{stripped}</p>")
    if in_list:
        html_lines.append("</ul>")

    link = f' &mdash; <a href="{source_url}">source</a>' if source_url else ""
    return (
        f'<h3>{meeting_date} &mdash; {doc_type}</h3>\n'
        f'<p class="meta">{title}{link}</p>\n'
        f'<div class="summary">\n{"".join(html_lines)}\n</div>\n'
    )


# ---------------------------------------------------------------------------
# Weekly digest
# ---------------------------------------------------------------------------


def send_weekly_digest(db: DB, config: EmailConfig, dry_run: bool = False) -> None:
    """
    Send a digest of all summaries created in the past 7 days, grouped by body.
    Silently skips if there are no new summaries.
    """
    rows = db.fetchall(
        """
        SELECT s.summary_text, s.created_at,
               d.body_slug, d.meeting_date, d.doc_type, d.title, d.source_url
        FROM summaries s
        JOIN documents d ON d.id = s.document_id
        WHERE s.created_at >= datetime('now', '-7 days')
        ORDER BY d.body_slug, d.meeting_date DESC
        """,
    )

    if not rows:
        logger.info("No new summaries in the past 7 days — skipping digest")
        return

    logger.info("Digest: %d summary/summaries to include", len(rows))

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
    html_parts.append(
        f"<p>New meeting summaries from {len(bodies)} governing "
        f"{'body' if len(bodies) == 1 else 'bodies'} this week.</p>\n"
    )

    for body_slug, body_rows in sorted(bodies.items()):
        html_parts.append(f"<h2>{body_slug}</h2>\n")
        for row in body_rows:
            html_parts.append(_render_summary_block(row))

    html_parts.append(_HTML_FOOTER)
    html = "".join(html_parts)

    if dry_run:
        logger.info("[dry-run] Would send digest: %r (%d summaries)", subject, len(rows))
        return

    _send_email(config, subject, html)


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
            '<p><strong>Summary</strong></p>\n'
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
    parser.add_argument(
        "--digest-only", action="store_true", help="Send weekly digest only"
    )
    parser.add_argument(
        "--alert-only", action="store_true", help="Check KP alert only"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview what would be sent without sending emails",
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
            send_weekly_digest(db, config, dry_run=args.dry_run)
        if run_alert:
            check_kp_alert(db, config, dry_run=args.dry_run)
    finally:
        db.close()


if __name__ == "__main__":
    main()
