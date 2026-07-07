"""Read-only health report for the Plainville Transparency v3.5 verification pass.

Usage:
    python -m pipeline.status
    python -m pipeline.status --db-path plainville.db
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv:
    load_dotenv(override=True)

PRIORITY_BODIES = [
    "King Philip School Committee",
    "Plainville School Committee",
    "Select Board",
    "Planning Board",
]

FAILURE_ALERT_BODIES = [
    "King Philip School Committee",
    "Plainville School Committee",
    "Select Board",
]

EXPECTED_COMMANDS = [
    (
        "status/health",
        "uv run python -m pipeline.status",
        "Implemented in v3.5 verification pass.",
    ),
    (
        "source verification",
        "uv run python -m pipeline.source_check",
        "Evidence-only check; writes source_check_runs but does not summarize, alert, or email.",
    ),
    (
        "source import",
        "uv run python -m pipeline.source_import",
        "Controlled document import; does not summarize, alert, digest, or email.",
    ),
    (
        "CivicPlus scrape dry-run",
        'uv run python -m pipeline.civicplus_scraper --dry-run --body "Select Board"',
        "Existing command; writes nothing with --dry-run.",
    ),
    (
        "BoardDocs scrape dry-run",
        "uv run python -m pipeline.boarddocs_scraper --dry-run",
        "Existing command; writes nothing with --dry-run.",
    ),
    (
        "King Philip scrape dry-run",
        "uv run python -m pipeline.kingphilip_scraper --dry-run",
        "Existing command; writes nothing with --dry-run.",
    ),
    (
        "summarize dry-run",
        "uv run python -m pipeline.summarize --dry-run",
        "Dry-run lists candidate documents without Gemini config or API calls.",
    ),
    (
        "digest dry-run",
        "uv run python -m pipeline.digest --digest-only --dry-run",
        "Dry-run previews digest recipients/content without Gmail config or sending.",
    ),
    (
        "KP alert dry-run",
        "uv run python -m pipeline.digest --alert-only --dry-run",
        "Dry-run previews KP alert candidates without Gmail config or sending.",
    ),
    (
        "recording metadata queue",
        "uv run python -m pipeline.recordings queue",
        "Metadata-only v3.6 queue; does not download media, transcribe, summarize, or email.",
    ),
    (
        "recording caption probe",
        "uv run python -m pipeline.recordings inspect-captions --provider-id 1026491",
        "One-recording metadata-only v3.6 probe; inspects provider page tracks.",
    ),
    (
        "recording pilot selection",
        "uv run python -m pipeline.recordings select-pilot --provider-id 1026491",
        "One-recording metadata marker for future pilot work; no media access.",
    ),
    (
        "recording audio plan",
        "uv run python -m pipeline.recordings plan-audio --provider-id 1026491 --dry-run",
        "Read-only audio-pilot plan for one queued recording; does not request media.",
    ),
    (
        "recording pilot artifacts",
        "uv run python -m pipeline.recordings prepare-pilot-artifacts --provider-id 1026491",
        "Manual local artifact prep for the one approved pilot; unpublished and not scheduled.",
    ),
    (
        "recording audio slice",
        "uv run python -m pipeline.recordings extract-audio-slice "
        "--provider-id 1026491 --start-seconds 0 --duration-seconds 30",
        "Manual one-slice extraction proof for the approved pilot; no transcription.",
    ),
    (
        "local site",
        "uv run uvicorn api.main:app --reload",
        "Existing command.",
    ),
    (
        "scheduler one-shot",
        "uv run python -m pipeline.scheduler --run-now",
        "Existing command; not fully non-destructive because it can write/send.",
    ),
    (
        "Windows daily scheduled task",
        r".\scripts\install_windows_task.ps1",
        "Registers a daily Windows task that runs scripts/run_pipeline.ps1.",
    ),
    (
        "tests",
        "uv run python -m unittest discover -s tests",
        "Dependency-free v3 tests for status reporting and DB insert/query behavior.",
    ),
]


@dataclass(frozen=True)
class BodyHealth:
    body_slug: str
    display_name: str | None
    document_count: int
    summary_count: int
    latest_fetch: str | None
    latest_meeting: str | None
    unsummarized_count: int
    upcoming_count: int
    past_week_count: int


@dataclass(frozen=True)
class SourceCheckHealth:
    run_id: str
    body_slug: str
    source_key: str
    scraper_name: str
    check_mode: str
    status: str
    started_at: str
    finished_at: str | None
    documents_found: int
    documents_inserted: int
    documents_skipped: int
    errors_count: int
    error_summary: str | None
    latest_document_date: str | None


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    uri = db_path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _fetchone(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> dict | None:
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row else None


def _fetchall(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def _table_count(conn: sqlite3.Connection, table: str) -> int:
    row = _fetchone(conn, f"SELECT COUNT(*) AS count FROM {table}")
    return int(row["count"]) if row else 0


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = _fetchone(
        conn,
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    )
    return row is not None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(value[:19], fmt)
        except ValueError:
            continue
    return None


def _days_since(value: str | None, *, today: date) -> int | None:
    parsed = _parse_datetime(value)
    if parsed is None:
        return None
    return (today - parsed.date()).days


def _load_body_health(conn: sqlite3.Connection) -> list[BodyHealth]:
    rows = _fetchall(
        conn,
        """
        SELECT
            COALESCE(b.slug, d.body_slug) AS body_slug,
            b.display_name,
            COUNT(DISTINCT d.id) AS document_count,
            COUNT(DISTINCT s.id) AS summary_count,
            MAX(d.fetched_at) AS latest_fetch,
            MAX(d.meeting_date) AS latest_meeting,
            SUM(CASE WHEN d.summarized = 0 THEN 1 ELSE 0 END) AS unsummarized_count,
            SUM(
                CASE
                    WHEN d.meeting_date >= date('now')
                     AND d.meeting_date <= date('now', '+7 days')
                    THEN 1 ELSE 0
                END
            ) AS upcoming_count,
            SUM(
                CASE
                    WHEN d.fetched_at >= datetime('now', '-7 days')
                    THEN 1 ELSE 0
                END
            ) AS past_week_count
        FROM documents d
        LEFT JOIN bodies b ON b.slug = d.body_slug
        LEFT JOIN summaries s ON s.document_id = d.id
        GROUP BY COALESCE(b.slug, d.body_slug), b.display_name
        ORDER BY body_slug
        """,
    )
    return [
        BodyHealth(
            body_slug=row["body_slug"],
            display_name=row.get("display_name"),
            document_count=int(row["document_count"] or 0),
            summary_count=int(row["summary_count"] or 0),
            latest_fetch=row.get("latest_fetch"),
            latest_meeting=row.get("latest_meeting"),
            unsummarized_count=int(row["unsummarized_count"] or 0),
            upcoming_count=int(row["upcoming_count"] or 0),
            past_week_count=int(row["past_week_count"] or 0),
        )
        for row in rows
    ]


def _status_for_body(body: BodyHealth | None, *, today: date, stale_days: int) -> str:
    if body is None:
        return "missing"

    days_since_fetch = _days_since(body.latest_fetch, today=today)
    if days_since_fetch is None:
        return "unknown"
    if days_since_fetch > stale_days:
        return f"stale ({days_since_fetch}d since fetch)"
    return f"recent ({days_since_fetch}d since fetch)"


def _load_latest_source_checks(conn: sqlite3.Connection) -> dict[str, SourceCheckHealth]:
    if not _table_exists(conn, "source_check_runs"):
        return {}

    rows = _fetchall(
        conn,
        """
        WITH latest AS (
            SELECT body_slug, MAX(datetime(started_at) || printf('%012d', id)) AS latest_key
            FROM source_check_runs
            GROUP BY body_slug
        )
        SELECT s.*
        FROM source_check_runs s
        JOIN latest l
          ON l.body_slug = s.body_slug
         AND l.latest_key = datetime(s.started_at) || printf('%012d', s.id)
        """,
    )
    return {
        row["body_slug"]: SourceCheckHealth(
            run_id=row["run_id"],
            body_slug=row["body_slug"],
            source_key=row["source_key"],
            scraper_name=row["scraper_name"],
            check_mode=row["check_mode"],
            status=row["status"],
            started_at=row["started_at"],
            finished_at=row.get("finished_at"),
            documents_found=int(row["documents_found"] or 0),
            documents_inserted=int(row["documents_inserted"] or 0),
            documents_skipped=int(row["documents_skipped"] or 0),
            errors_count=int(row["errors_count"] or 0),
            error_summary=row.get("error_summary"),
            latest_document_date=row.get("latest_document_date"),
        )
        for row in rows
    }


def _load_alert_candidates(conn: sqlite3.Connection) -> dict[str, int]:
    kp_policy = _fetchone(
        conn,
        """
        SELECT COUNT(*) AS count
        FROM documents
        WHERE body_slug = 'King Philip School Committee'
          AND lower(title) LIKE '%policy%'
          AND alerted = 0
          AND meeting_date >= date('now')
          AND meeting_date <= date('now', '+7 days')
        """,
    )
    dei_crt = _fetchone(
        conn,
        """
        SELECT COUNT(DISTINCT d.id) AS count
        FROM documents d
        LEFT JOIN summaries s ON s.document_id = d.id
        WHERE lower(COALESCE(d.title, '') || ' ' || COALESCE(s.summary_text, ''))
              LIKE '%dei%'
           OR lower(COALESCE(d.title, '') || ' ' || COALESCE(s.summary_text, ''))
              LIKE '%crt%'
        """,
    )
    return {
        "kp_policy_upcoming_unalerted": int(kp_policy["count"] if kp_policy else 0),
        "dei_crt_mentions": int(dei_crt["count"] if dei_crt else 0),
    }


def build_report(db_path: Path, *, stale_days: int) -> dict[str, Any]:
    today = date.today()
    if not db_path.exists():
        return {
            "ok": False,
            "db_path": str(db_path),
            "error": "Database file does not exist.",
        }

    with closing(_connect_readonly(db_path)) as conn:
        body_health = _load_body_health(conn)
        body_by_slug = {body.body_slug: body for body in body_health}
        source_checks = _load_latest_source_checks(conn)
        has_source_check_table = _table_exists(conn, "source_check_runs")
        priority = []
        for slug in PRIORITY_BODIES:
            body = body_by_slug.get(slug)
            source_check = source_checks.get(slug)
            priority.append(
                {
                    "body_slug": slug,
                    "failure_alert_priority": slug in FAILURE_ALERT_BODIES,
                    "status": _status_for_body(body, today=today, stale_days=stale_days),
                    "source_check": source_check.__dict__ if source_check else None,
                    "document_count": body.document_count if body else 0,
                    "summary_count": body.summary_count if body else 0,
                    "latest_fetch": body.latest_fetch if body else None,
                    "latest_meeting": body.latest_meeting if body else None,
                    "unsummarized_count": body.unsummarized_count if body else 0,
                    "upcoming_count": body.upcoming_count if body else 0,
                    "past_week_count": body.past_week_count if body else 0,
                }
            )
        select_board = body_by_slug.get("Select Board")
        select_board_source_check = source_checks.get("Select Board")
        select_board_missing = (
            select_board is None
            or select_board.document_count == 0
            or (
                select_board_source_check is not None
                and select_board_source_check.documents_found == 0
            )
        )

        unsummarized = _fetchone(
            conn,
            "SELECT COUNT(*) AS count FROM documents WHERE summarized = 0",
        )
        recent_summaries = _fetchone(
            conn,
            """
            SELECT COUNT(*) AS count
            FROM summaries
            WHERE created_at >= datetime('now', '-7 days')
            """,
        )
        newest_documents = _fetchall(
            conn,
            """
            SELECT id, body_slug, meeting_date, doc_type, title, fetched_at, summarized, alerted
            FROM documents
            ORDER BY fetched_at DESC, id DESC
            LIMIT 8
            """,
        )

        return {
            "ok": True,
            "generated_on": today.isoformat(),
            "db_path": str(db_path),
            "stale_days": stale_days,
            "counts": {
                "bodies": _table_count(conn, "bodies"),
                "meetings": _table_count(conn, "meetings"),
                "documents": _table_count(conn, "documents"),
                "summaries": _table_count(conn, "summaries"),
                "source_check_runs": (
                    _table_count(conn, "source_check_runs") if has_source_check_table else None
                ),
                "unsummarized_documents": int(unsummarized["count"] if unsummarized else 0),
                "summaries_created_past_7_days": int(
                    recent_summaries["count"] if recent_summaries else 0
                ),
            },
            "all_bodies": [body.__dict__ for body in body_health],
            "priority_bodies": priority,
            "source_check_evidence_available": has_source_check_table,
            "latest_source_checks": {
                body_slug: source_check.__dict__
                for body_slug, source_check in source_checks.items()
            },
            "alert_candidates": _load_alert_candidates(conn),
            "newest_documents": newest_documents,
            "existing_command_surface": EXPECTED_COMMANDS,
            "missing_or_unclear": [
                item
                for item in [
                    (
                        "Select Board source is reachable, but recent source checks found "
                        "no body-specific Select Board documents."
                    )
                    if select_board_missing
                    else None,
                    (
                        "No source_check_runs evidence exists yet; source failure status is "
                        "inferred from DB recency."
                    )
                    if not has_source_check_table or not source_checks
                    else None,
                ]
                if item
            ],
            "deferred_future_updates": [
                (
                    "DEI/CRT and AI-importance alerting are parked as potential future "
                    "updates, not active v3.5 scope."
                ),
                (
                    "Minutes-lag tracking is parked until the trial period produces enough "
                    "source history to compare meeting dates, draft packet availability, "
                    "approval dates, and approved-minutes posting dates."
                ),
            ],
        }


def _print_section(title: str) -> None:
    print()
    print(title)
    print("-" * len(title))


def print_text_report(report: dict[str, Any]) -> None:
    print("Plainville Transparency v3.5 Status")
    print("=" * 37)
    print(f"Generated: {report.get('generated_on', 'unknown')}")
    print(f"Database:  {report['db_path']}")

    if not report.get("ok"):
        print(f"ERROR: {report.get('error')}")
        return

    counts = report["counts"]
    _print_section("Current Source / Database Health")
    print(f"Bodies:                 {counts['bodies']}")
    print(f"Meetings:               {counts['meetings']}")
    print(f"Documents:              {counts['documents']}")
    print(f"Summaries:              {counts['summaries']}")
    if counts.get("source_check_runs") is not None:
        print(f"Source check runs:      {counts['source_check_runs']}")
    print(f"Unsummarized documents: {counts['unsummarized_documents']}")
    print(f"Summaries past 7 days:  {counts['summaries_created_past_7_days']}")

    _print_section("Priority Body Coverage")
    for row in report["priority_bodies"]:
        alert_marker = "failure-alert" if row["failure_alert_priority"] else "digest-only"
        print(f"* {row['body_slug']} [{alert_marker}]")
        print(f"  status:          {row['status']}")
        source_check = row.get("source_check")
        if source_check:
            print(
                "  source check:    "
                f"{source_check['status']} at {source_check['started_at']} "
                f"({source_check['documents_inserted']} inserted, "
                f"{source_check['documents_skipped']} skipped, "
                f"{source_check['errors_count']} errors)"
            )
        else:
            print("  source check:    no evidence")
        print(f"  documents:       {row['document_count']}")
        print(f"  summaries:       {row['summary_count']}")
        print(f"  latest fetch:    {row['latest_fetch'] or 'none'}")
        print(f"  latest meeting:  {row['latest_meeting'] or 'none'}")
        print(f"  upcoming docs:   {row['upcoming_count']}")
        print(f"  fetched 7d docs: {row['past_week_count']}")
        print(f"  unsummarized:    {row['unsummarized_count']}")

    _print_section("Alert Candidate Snapshot")
    candidates = report["alert_candidates"]
    print(f"Upcoming unalerted KP policy items: {candidates['kp_policy_upcoming_unalerted']}")
    print(f"DEI/CRT title or summary mentions:  {candidates['dei_crt_mentions']} (deferred)")
    print("AI-importance alerting:             deferred")

    _print_section("Newest Documents")
    for row in report["newest_documents"]:
        title = (row.get("title") or "").strip()
        if len(title) > 80:
            title = title[:77] + "..."
        print(
            f"* #{row['id']} {row['body_slug']} | {row['meeting_date']} | "
            f"{row['doc_type']} | summarized={row['summarized']} | {title}"
        )

    _print_section("Existing Command Surface")
    for name, command, note in report["existing_command_surface"]:
        print(f"* {name}: {command}")
        print(f"  {note}")

    _print_section("Missing Or Unclear")
    missing_or_unclear = report["missing_or_unclear"]
    if not missing_or_unclear:
        print("* None.")
    for item in report["missing_or_unclear"]:
        if item:
            print(f"* {item}")

    deferred = report.get("deferred_future_updates", [])
    if deferred:
        _print_section("Deferred Future Updates")
        for item in deferred:
            print(f"* {item}")

    _print_section("Safest Next Code Change")
    if missing_or_unclear:
        print("Investigate the remaining source/status gap with existing source_check evidence.")
    else:
        print("No active source mapping fix is indicated by the current status report.")
    print("Keep DEI/CRT and AI-importance alerting out of the current verification pass.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Print a read-only v3.5 health report for the Plainville database.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--db-path",
        default=os.environ.get("DB_PATH", "plainville.db"),
        help="SQLite database file path",
    )
    parser.add_argument(
        "--stale-days",
        type=int,
        default=7,
        help="Mark a priority body stale when latest fetch is older than this many days",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text")
    args = parser.parse_args()

    report = build_report(Path(args.db_path), stale_days=args.stale_days)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_text_report(report)


if __name__ == "__main__":
    main()
