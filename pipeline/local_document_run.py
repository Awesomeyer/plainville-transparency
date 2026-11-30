"""Discover documents, prepare Terra summaries, and update a private local preview."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import time
import uuid
from collections import defaultdict
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests

from api.automatic_summary import EASTERN, DocumentSource, load_snapshot, preview_location
from api.rendering import safe_http_url
from pipeline.codex_account import utc_now
from pipeline.db import get_db
from pipeline.source_import import IMPORTABLE_BODIES, run_source_import
from pipeline.terra_runner import (
    WRITER_GUARD,
    WRITER_MARKER,
    atomic_json,
    run_document_job_locked,
    single_writer,
)

DOCUMENT_HOSTS = frozenset({"go.boarddocs.com", "www.kingphilip.org", "www.plainville.ma.us"})
MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_TEXT_BYTES = 256 * 1024
LISTING_LIMITS = (
    "CivicPlus checks the current-year categories, including shared notices.",
    "King Philip checks matching PDFs on its current listing. Google Drive links are excluded.",
    "BoardDocs checks current-year and upcoming entries plus selected pilot dates. "
    "General linked exhibits are omitted and listed where observed.",
)


def _read_state(path):
    if path.is_symlink() or path.stat().st_nlink != 1:
        raise ValueError(f"Linked pilot state refused: {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def _open_pilot(source_db, output, start_date, pilot_ids, today):
    source = Path(source_db).resolve(strict=True)
    local_db, settings_file = output / "pilot.db", output / "pilot.json"
    if (
        not source.is_file()
        or source.is_relative_to(output.resolve())
        or (local_db.exists() and source.samefile(local_db))
    ):
        raise ValueError("Source must be a distinct SQLite database outside the preview directory")

    if settings_file.exists():
        settings = _read_state(settings_file)
        if settings["source_db"] != str(source):
            raise ValueError("Pilot is bound to another source database path")
        if start_date and settings["start_date"] != start_date.isoformat():
            raise ValueError("Start date is already set for this pilot")
        if pilot_ids and settings["pilot_ids"] != sorted(set(pilot_ids)):
            raise ValueError("Pilot meeting IDs are already set for this pilot")
        for path in (
            local_db,
            *(output / f"pilot.db{suffix}" for suffix in ("-journal", "-shm", "-wal")),
        ):
            if path.is_symlink() or (path.exists() and path.stat().st_nlink != 1):
                raise ValueError(f"Linked pilot database refused: {path.name}")
        if not local_db.is_file():
            raise ValueError("Pilot database is missing. Restore it or choose a new directory")
        return local_db, settings

    if any(path.name not in {WRITER_GUARD, WRITER_MARKER} for path in output.iterdir()):
        raise ValueError("Choose a dedicated empty directory for a new pilot")
    if start_date and start_date > today:
        raise ValueError("Start date cannot be in the future")
    if any(type(item) is not int or item <= 0 for item in pilot_ids):
        raise ValueError("Pilot meeting IDs must be positive integers")
    temporary = output / f".pilot-{uuid.uuid4().hex}.db"
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(temporary)) as backup:
                original.backup(backup)
        db = get_db(str(temporary))
        try:
            meetings = db.fetchall("SELECT id, body_slug, meeting_date FROM meetings")
            allowed = {row["id"] for row in meetings if row["body_slug"] in IMPORTABLE_BODIES}
            if set(pilot_ids) - allowed:
                raise ValueError("Pilot meeting IDs must belong to the four configured boards")
            initial_max = db.fetchone("SELECT COALESCE(MAX(id), 0) AS id FROM documents")["id"]
        finally:
            db.close()
        os.replace(temporary, local_db)
    finally:
        temporary.unlink(missing_ok=True)
    settings = {
        "source_db": str(source),
        "start_date": (start_date or today).isoformat(),
        "pilot_ids": sorted(set(pilot_ids)),
        "initial_max_id": initial_max,
        "listing_baselines": {},
        "association_issues": {},
        "coverage_gaps": {},
    }
    atomic_json(settings_file, settings)
    return local_db, settings


def _validate_download_url(url):
    if not safe_http_url(url, allowed_hosts=DOCUMENT_HOSTS) or urlsplit(url).scheme != "https":
        raise ValueError("Document URL or redirect is outside approved HTTPS source hosts")


def download_pdf(url, target):
    """Fetch one official PDF with explicit redirect, size and time bounds."""
    deadline = time.monotonic() + 60
    with requests.Session() as http:
        for _ in range(5):
            _validate_download_url(url)
            timeout = max(0.1, min(15, deadline - time.monotonic()))
            if time.monotonic() >= deadline:
                raise TimeoutError("Document download time limit reached")
            headers = {}
            if urlsplit(url).hostname == "www.kingphilip.org":
                headers["User-Agent"] = (
                    "PlainvilleTransparencyBot/1.0 (civic transparency project; contact: see site)"
                )
            with http.get(
                url, headers=headers, stream=True, allow_redirects=False, timeout=timeout
            ) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers["Location"])
                    continue
                response.raise_for_status()
                if response.status_code != 200:
                    raise ValueError(f"Unexpected document HTTP status {response.status_code}")
                declared = response.headers.get("Content-Length", "")
                if declared.isdecimal() and int(declared) > MAX_PDF_BYTES:
                    raise ValueError("PDF exceeds the 50 MiB download limit")
                with target.open("xb") as stream:
                    size = 0
                    for chunk in response.iter_content(chunk_size=64 * 1024):
                        size += len(chunk)
                        if size > MAX_PDF_BYTES:
                            raise ValueError("PDF exceeds the 50 MiB download limit")
                        if time.monotonic() >= deadline:
                            raise TimeoutError("Document download time limit reached")
                        stream.write(chunk)
                break
        else:
            raise ValueError("Too many document redirects")
    with target.open("rb") as stream:
        if not stream.read(5) == b"%PDF-":
            raise ValueError("Official document URL did not return a PDF")


def _media(row):
    url = urlsplit(row["source_url"])
    fmt = row["document_format"]
    if (
        fmt == "html"
        and row["body"] == "Plainville School Committee"
        and url.hostname == "go.boarddocs.com"
        and (row["content_text"] or "").strip()
    ):
        return "text"
    if (
        fmt in {"text_pdf", "scanned_pdf"}
        or url.path.lower().endswith(".pdf")
        or (
            fmt == "unknown"
            and url.hostname == "www.plainville.ma.us"
            and url.path.lower().startswith("/agendacenter/viewfile/")
        )
    ):
        return "pdf"
    return None


def _source_kind(row):
    doc_type = row["doc_type"].lower()
    if "minutes" in doc_type or (
        row["body"] == "King Philip School Committee"
        and re.search(r"\bminutes\b", row["title"] or "", flags=re.I)
        and not re.search(r"\bagenda\b|\bpacket\b", row["title"] or "", flags=re.I)
    ):
        return "minutes"
    if "agenda" in doc_type:
        return "agenda"
    return "packet" if "packet" in doc_type else "exhibit"


def _prepare_source(row, media, output, run_dir, fetch):
    _validate_download_url(row["source_url"])
    path = run_dir / f"document-{row['id']}.{'pdf' if media == 'pdf' else 'txt'}"
    if media == "text":
        text = row["content_text"].encode("utf-8")
        if len(text) > MAX_TEXT_BYTES:
            raise ValueError("BoardDocs saved text exceeds the 256 KiB pilot limit")
        path.write_bytes(text)
    else:
        fetch(row["source_url"], path)
    return DocumentSource(
        document_id=row["id"],
        title=row["title"] or row["doc_type"],
        url=row["source_url"],
        kind=_source_kind(row),
        media=media,
        meeting_date=row["meeting_date"],
        saved_path=path.relative_to(output).as_posix(),
        retrieved_at=utc_now() if media == "pdf" else row["fetched_at"],
    )


def _discover(local_db, settings, importer):
    results = []
    for body in IMPORTABLE_BODIES:
        db = get_db(str(local_db))
        try:
            pilot_dates = tuple(
                row["meeting_date"]
                for row in db.fetchall(
                    "SELECT id, meeting_date FROM meetings WHERE body_slug = ?", (body,)
                )
                if row["id"] in settings["pilot_ids"]
            )
        finally:
            db.close()
        try:
            checks = importer(
                db_path=str(local_db), bodies=[body], pilot=True, pilot_dates=pilot_dates
            )
            if not checks:
                raise RuntimeError("Importer returned no discovery result")
        except Exception as exc:
            results.append({"body": body, "status": "failed", "errors": [str(exc)]})
            continue
        for check in checks:
            results.append(
                {
                    "body": body,
                    "status": check.status,
                    "found": check.documents_found,
                    "inserted": check.documents_inserted,
                    "already_known": check.documents_skipped,
                    "errors": check.errors,
                    "association_issues": check.association_issues,
                }
            )
            for name in ("association_issues", "coverage_gaps"):
                for day, details in getattr(check, name).items():
                    settings[name].setdefault(body, {})[day] = sorted(set(details))

        # First listing establishes which older links were already visible at activation.
        if body not in settings["listing_baselines"] and any(
            check.status in {"success", "partial"} for check in checks
        ):
            db = get_db(str(local_db))
            try:
                maximum = db.fetchone(
                    "SELECT MAX(id) AS id FROM documents WHERE body_slug = ?", (body,)
                )["id"]
            finally:
                db.close()
            settings["listing_baselines"][body] = maximum or settings["initial_max_id"]
    return results


def _meeting_documents(local_db, settings, report):
    db = get_db(str(local_db))
    try:
        rows = db.fetchall("""
            SELECT d.*, m.body_slug AS body, m.meeting_date AS date
            FROM documents d LEFT JOIN meetings m ON m.id = d.meeting_id
            ORDER BY d.id
        """)
    finally:
        db.close()
    groups = defaultdict(list)
    start = date.fromisoformat(settings["start_date"])

    def eligible(row):
        if row["id"] > settings["initial_max_id"]:
            return row["id"] > settings["listing_baselines"].get(
                row["body"], settings["initial_max_id"]
            )
        # SQLite's default fetched_at is UTC even when its timestamp has no offset.
        try:
            fetched_at = datetime.fromisoformat(row["fetched_at"])
        except ValueError:
            report["association_issues"].append(f"Document {row['id']} has an invalid fetch date")
            return False
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=UTC)
        return fetched_at.astimezone(EASTERN).date() >= start

    for row in rows:
        if row["body_slug"] not in IMPORTABLE_BODIES:
            continue
        if (
            row["body_slug"] != row["body"]
            or row["meeting_date"] != row["date"]
            or not row["meeting_date"]
        ):
            report["association_issues"].append(
                f"Document {row['id']} has an inconsistent meeting association "
                f"({row['source_url']})"
            )
            continue
        try:
            date.fromisoformat(row["date"])
        except ValueError:
            report["association_issues"].append(f"Document {row['id']} has an invalid meeting date")
            continue
        groups[row["meeting_id"]].append(row)
    return {
        meeting_id: rows
        for meeting_id, rows in groups.items()
        if date.fromisoformat(rows[0]["date"]) >= start
        or meeting_id in settings["pilot_ids"]
        or any(eligible(row) for row in rows)
    }


def _record_failure(failures, path, ids, stage, reason, instant):
    for identity in map(str, ids):
        prior = failures.get(identity, {})
        failures[identity] = {
            "attempts": prior.get("attempts", 0) + 1,
            "last_attempt": instant.isoformat(),
            "stage": stage,
            "reason": reason,
        }
    atomic_json(path, failures)


def _handle_meeting(
    output, meeting_id, rows, failures, failure_path, settings, report, instant, fetch, run_model
):
    body, day = rows[0]["body"], rows[0]["meeting_date"]
    issues = list(settings["association_issues"].get(body, {}).get(day, []))
    if body == "King Philip School Committee":
        subcommittee = [
            row for row in rows if re.search(r"\bsub[ -]?committee\b", row["title"] or "", re.I)
        ]
        if subcommittee:
            links = ", ".join(row["source_url"] for row in rows)
            if len(subcommittee) < len(rows):
                issues.append(
                    f"School Committee and subcommittee documents share one meeting ID: {links}"
                )
            else:
                issues.append(f"Subcommittee documents are outside School Committee scope: {links}")
    if issues:
        report["association_issues"].extend(f"Meeting {meeting_id}: {issue}" for issue in issues)
        return
    meeting = {"meeting_id": meeting_id, "body": body, "meeting_date": day}
    prior = None
    target = output / f"meeting-{meeting_id}.json"
    try:
        if target.exists() or target.is_symlink():
            prior = load_snapshot(output, meeting_id)
            if prior.body != body or prior.meeting_date != day:
                raise ValueError("Existing page belongs to a different body or date")
            by_id = {row["id"]: row for row in rows}
            for item in prior.document_sources:
                if by_id.get(item.document_id, {}).get("source_url") != item.url:
                    raise ValueError(f"Existing page includes inconsistent ID {item.document_id}")
    except (OSError, ValueError) as exc:
        report["association_issues"].append(f"Meeting {meeting_id}: {exc}")
        return

    sources = list(prior.document_sources) if prior else []
    completed = set(prior.completed_document_ids) if prior else set()
    gaps = list(settings["coverage_gaps"].get(body, {}).get(day, []))
    pending = []
    for row in rows:
        doc_id = row["id"]
        if doc_id in completed:
            report["completed_skipped"] += 1
            failures.pop(str(doc_id), None)
            continue
        try:
            media = _media(row)
        except ValueError:
            media = None
        if media is None:
            gaps.append(f"Unavailable or unsupported document: {row['title'] or row['doc_type']}")
            continue
        failed = failures.get(str(doc_id))
        if failed and (
            failed["attempts"] >= 2
            or datetime.fromisoformat(failed["last_attempt"]).astimezone(EASTERN).date()
            >= instant.date()
        ):
            gaps.append(f"Processing pending for {row['title'] or row['doc_type']}.")
            continue
        pending.append((row, media))
    if gaps:
        report["coverage_gaps"][str(meeting_id)] = sorted(set(gaps))
    if not pending:
        return
    if prior and prior.recording_source:
        report["association_issues"].append(
            f"Meeting {meeting_id}: new documents require a recording-aware update; "
            "existing coverage was preserved."
        )
        return
    new_ids = [row["id"] for row, _ in pending]
    gate = report.get("allowance_deferral")
    if gate:
        report["deferred"].append({**meeting, "document_ids": new_ids, "reason": gate})
        return

    run_dir = preview_location(output / "runs" / uuid.uuid4().hex)
    run_dir.mkdir(parents=True)
    for row, media in pending:
        try:
            sources.append(_prepare_source(row, media, output, run_dir, fetch))
        except Exception as exc:
            _record_failure(failures, failure_path, [row["id"]], "fetch", str(exc), instant)
            report["jobs"].append(
                {
                    **meeting,
                    "document_ids": [row["id"]],
                    "metrics": {"status": "failed", "stage": "fetch", "reason": str(exc)},
                }
            )
            return

    if not any(item.kind in {"agenda", "packet"} for item in sources):
        gaps.append("An official agenda or packet is unavailable in the saved source set.")
    result = run_model(meeting, sources, new_ids, sorted(set(gaps)), output, run_dir)
    metrics = result["metrics"]
    report["jobs"].append({**meeting, "document_ids": new_ids, **result})
    if metrics["status"] == "deferred":
        report["allowance_deferral"] = metrics["reason"]
        report["deferred"].append({**meeting, "document_ids": new_ids, "reason": metrics["reason"]})
    elif metrics["status"] == "failed":
        failed_id = metrics.get("failed_document_id")
        charged = [failed_id] if failed_id in new_ids else new_ids
        _record_failure(
            failures, failure_path, charged, metrics["stage"], metrics["reason"], instant
        )
    else:
        for doc_id in new_ids:
            failures.pop(str(doc_id), None)


def run_document_pipeline(
    source_db,
    output,
    *,
    start_date=None,
    pilot_ids=(),
    now=None,
    importer=run_source_import,
    fetch=download_pdf,
    run_model=run_document_job_locked,
):
    output = preview_location(output)
    output.mkdir(parents=True, exist_ok=True)
    instant = (now or datetime.now(UTC)).astimezone(EASTERN)
    report = {
        "started_at": instant.isoformat(),
        "listing_limits": LISTING_LIMITS,
        "jobs": [],
        "deferred": [],
        "completed_skipped": 0,
        "warnings": [],
        "association_issues": [],
        "coverage_gaps": {},
    }
    with single_writer(output):
        local_db, settings = _open_pilot(source_db, output, start_date, pilot_ids, instant.date())
        failure_path = output / "failures.json"
        failures = _read_state(failure_path) if failure_path.exists() else {}
        report["discovery"] = _discover(local_db, settings, importer)
        atomic_json(output / "pilot.json", settings)
        groups = _meeting_documents(local_db, settings, report)

        def priority(meeting_id):
            delta = (date.fromisoformat(groups[meeting_id][0]["date"]) - instant.date()).days
            return delta < 0, abs(delta), meeting_id

        for meeting_id in sorted(groups, key=priority):
            _handle_meeting(
                output,
                meeting_id,
                groups[meeting_id],
                failures,
                failure_path,
                settings,
                report,
                instant,
                fetch,
                run_model,
            )
        report["failures"] = [
            {
                "document_id": int(doc_id),
                **failure,
                "status": "needs_attention" if failure["attempts"] >= 2 else "retry_next_day",
            }
            for doc_id, failure in sorted(failures.items(), key=lambda item: int(item[0]))
        ]
        for path, data in ((failure_path, failures), (output / "document-run.json", report)):
            try:
                atomic_json(path, data)
            except OSError as exc:
                report["warnings"].append(f"Could not save {path.name}: {exc}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--start-date", type=date.fromisoformat, help="Eastern activation date")
    parser.add_argument("--pilot-meeting-id", type=int, action="append", default=[])
    args = parser.parse_args()
    try:
        report = run_document_pipeline(
            args.source_db, args.output, start_date=args.start_date, pilot_ids=args.pilot_meeting_id
        )
    except FileExistsError as exc:
        if Path(exc.filename or "").name == WRITER_MARKER:
            parser.exit(2, f"Preview writer unavailable: {exc.strerror}.\n")
        parser.exit(2, f"Local document run failed: {exc}\n")
    except (KeyError, OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        parser.exit(2, f"Local document run failed: {exc}\n")
    print(json.dumps(report, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
