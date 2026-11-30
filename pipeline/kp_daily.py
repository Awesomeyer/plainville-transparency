"""Prepare local King Philip meeting updates for the latest due Eastern day."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sqlite3
import tempfile
import uuid
from collections import defaultdict
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from api.automatic_summary import EASTERN, load_snapshot, preview_location
from pipeline.db import get_db, insert_or_update_meeting_video
from pipeline.digest import EmailConfig, _send_email
from pipeline.kp_recording import (
    RecordingAssociationError,
    is_kp_committee_title,
    is_subcommittee_title,
    load_recording,
    prepare_recording,
)
from pipeline.kp_videos import (
    BODY_SLUG,
    TELVUE_PROVIDER,
    MeetingVideo,
    _fetch_telvue_playlist_items,
)
from pipeline.local_document_run import (
    _media,
    _open_pilot,
    _prepare_source,
    _read_state,
    _source_kind,
    download_pdf,
)
from pipeline.source_import import run_source_import
from pipeline.terra_runner import WRITER_MARKER, atomic_json, run_document_job_locked, single_writer

STATE_NAME = "kp-daily-state.json"
REPORT_NAME = "kp-daily-report.json"
NO_AGENDA = "An official agenda or packet is unavailable in the saved source set."
RETAIN_MEDIA = timedelta(days=30)
OCTOBER_PACKET_BASE = (
    "https://www.kingphilip.org/wp-content/uploads/2026/10/School-Committee-Meeting-101926"
)
OCTOBER_PACKET_VERSIONS = {
    OCTOBER_PACKET_BASE + ".pdf": (
        "f0bfcf97237bd01c51ea62e1cc04290bb401fd50e87298d80ddcc8bad8f1cfee"
    ),
    OCTOBER_PACKET_BASE + "-pub-2.pdf": (
        "289a343e0de87a48da7a4d7400923258c648d0b447bf53c947b660613f6e5161"
    ),
}


def _verified_october_packet_rows(run, rows, fetch):
    # November 30 review found identical scanned pages with different PDF metadata.
    # Recheck both exact file versions before omitting the additional listing URL.
    packets = [row for row in rows if _source_kind(row) == "packet"]
    if len(packets) != 2 or {row["source_url"] for row in packets} != set(OCTOBER_PACKET_VERSIONS):
        return rows
    try:
        with tempfile.TemporaryDirectory() as workspace:
            for index, row in enumerate(packets):
                target = Path(workspace) / f"packet-{index}.pdf"
                fetch(row["source_url"], target)
                if (
                    hashlib.sha256(target.read_bytes()).hexdigest()
                    != OCTOBER_PACKET_VERSIONS[row["source_url"]]
                ):
                    raise ValueError("October 19 packet version changed")
    except Exception as exc:
        run.report["warnings"].append(f"October 19 duplicate packet check: {exc}")
        return rows
    alias = next(url for url in OCTOBER_PACKET_VERSIONS if url.endswith("-pub-2.pdf"))
    run.report["warnings"].append("October 19 verified duplicate packet listing omitted: " + alias)
    return [row for row in rows if row["source_url"] != alias]


def due_date(instant):
    eastern = instant.astimezone(EASTERN)
    return eastern.date() - timedelta(days=eastern.hour < 8)


class DailyRun:
    def __init__(self, output, state, instant, day, settings):
        self.output = output
        self.state = state
        self.instant = instant
        self.day = day.isoformat()
        self.start = date.fromisoformat(state["start_date"])
        self.pilot_ids = set(settings["pilot_ids"])
        self.report = {
            "due_date": self.day,
            "started_at": instant.isoformat(),
            "discovery": {},
            "jobs": [],
            "held": {},
            "deferred": [],
            "sources_skipped": 0,
            "media_removed": [],
            "warnings": [],
        }

    def save(self):
        atomic_json(self.output / STATE_NAME, self.state)

    def observe(self, key, reason):
        issues = self.state["dependencies"]
        if reason is None:
            issues.pop(key, None)
        elif key not in issues:
            issues[key] = {"first_day": self.day, "reason": reason}
        else:
            issue = issues[key]
            issue["reason"] = reason
            if issue["first_day"] != self.day:
                self.notice(f"{key}:{issue['first_day']}", reason)
        self.save()

    def notice(self, key, message):
        previous = self.state["notices"].get(key)
        if previous is None or previous["message"] != message:
            self.state["notices"][key] = {"message": message, "status": "pending"}

    def hold(self, key, message):
        self.report["held"][key] = message
        self.notice(f"hold:{key}", f"{message} Check the official source association.")

    def ready(self, key):
        failure = self.state["failures"].get(key)
        return not failure or (failure["attempts"] < 2 and failure["last_day"] < self.day)

    def fail(self, key, meeting, stage, reason):
        failures = self.state["failures"]
        attempts = failures.get(key, {}).get("attempts", 0) + 1
        failures[key] = {
            "attempts": attempts,
            "last_day": self.day,
            "stage": stage,
            "reason": reason,
            **meeting,
        }
        if attempts >= 2:
            self.notice(
                key,
                f"{meeting['body']} {meeting['meeting_date']} ({key}) failed during "
                f"{stage}: {reason}. Review its sources and local run files.",
            )
        self.save()

    def deferred(self, meeting, keys):
        gate = self.report.get("allowance_deferral")
        if gate:
            self.report["deferred"].append({**meeting, "sources": keys, "reason": gate})
        return bool(gate)

    def generate(
        self, run_model, meeting, sources, new_ids, gaps, run_dir, *, recording=None, video_key=None
    ):
        keys = [f"document:{item}" for item in new_ids]
        if video_key:
            keys.append(video_key)
        try:
            result = run_model(
                meeting,
                sources,
                new_ids,
                sorted(set(gaps)),
                self.output,
                run_dir,
                recording=recording,
            )
        except Exception as exc:
            result = {"metrics": {"status": "failed", "stage": "generation", "reason": str(exc)}}
        metrics = result["metrics"]
        self.report["jobs"].append({**meeting, "sources": keys, **result})
        observation = metrics.get("allowance_status")
        if metrics["status"] == "deferred":
            self.report["allowance_deferral"] = metrics["reason"]
            self.observe("allowance", None if observation == "reserve" else metrics["reason"])
            self.deferred(meeting, keys)
        elif metrics["status"] == "failed":
            if observation == "available":
                self.observe("allowance", None)
            failed_doc = metrics.get("failed_document_id")
            if failed_doc in new_ids:
                keys = [f"document:{failed_doc}"]
            for key in keys:
                self.fail(key, meeting, metrics["stage"], metrics["reason"])
        else:
            if observation == "available":
                self.observe("allowance", None)
            for key in keys:
                self.state["failures"].pop(key, None)
            self.save()

    def new_run_dir(self):
        path = preview_location(self.output / "runs" / uuid.uuid4().hex)
        path.mkdir(parents=True)
        return path

    def media_cleanup(self):
        # Reconcile snapshots first, including commits completed before the daily state write.
        for run_id, record in list(self.state["media"].items()):
            try:
                prior = load_snapshot(self.output, record["meeting_id"])
            except (OSError, ValueError):
                prior = None
            if (
                not record["processed_at"]
                and prior
                and prior.recording_source
                and prior.recording_source.url == record["source_url"]
            ):
                record["processed_at"] = prior.published_at
            processed_at = record["processed_at"]
            if (
                not processed_at
                or self.instant - datetime.fromisoformat(processed_at) < RETAIN_MEDIA
            ):
                continue
            try:
                if not re.fullmatch(r"[0-9a-f]{32}", run_id):
                    raise ValueError("Invalid media run ID")
                path = preview_location(self.output / "runs" / run_id / "media")
                chunks = [*path.glob("chunk-*.flac"), path / "chunks.csv"]
                for chunk in chunks:
                    owned = chunk.name == "chunks.csv" or re.fullmatch(
                        r"chunk-\d{3}\.flac", chunk.name
                    )
                    if (
                        owned
                        and chunk.is_file()
                        and not chunk.is_symlink()
                        and chunk.stat().st_nlink == 1
                    ):
                        chunk.unlink()
                        self.report["media_removed"].append(
                            chunk.relative_to(self.output).as_posix()
                        )
                if path.exists():
                    path.rmdir()
            except (OSError, ValueError) as exc:
                self.report["warnings"].append(f"Media cleanup {run_id}: {exc}")
                continue
            self.state["media"].pop(run_id)
        self.save()

    def finish(self, send):
        pending = {
            key: item for key, item in self.state["notices"].items() if item["status"] == "pending"
        }
        self.save()
        if pending and send:
            try:
                send([row["message"] for row in pending.values()])
            except Exception as exc:
                self.report["mail_error"] = type(exc).__name__
            else:
                for row in pending.values():
                    row.update(status="delivered", delivered_day=self.day)
                self.save()
        self.report.update(
            status="complete",
            finished_at=datetime.now(UTC).isoformat(),
            failures={
                key: {
                    **row,
                    "status": "needs_attention" if row["attempts"] >= 2 else "retry_next_day",
                }
                for key, row in self.state["failures"].items()
            },
            dependencies=self.state["dependencies"],
            pending_alerts=sum(
                item["status"] == "pending" for item in self.state["notices"].values()
            ),
        )
        atomic_json(self.output / REPORT_NAME, self.report)
        self.state["completed_day"] = self.day
        self.save()
        return self.report


def _discover(run, db, path, importer, list_videos):
    try:
        (result,) = importer(db_path=str(path), bodies=(BODY_SLUG,), pilot=True)
        # Archive conflicts already present at activation are not current work.
        # Retain new conflicts even when they concern an older meeting.
        baseline = run.state.get("association_baseline")
        observed = sorted(
            {issue for issues in result.association_issues.values() for issue in issues}
        )
        pilot_days = {
            row["meeting_date"]
            for row in db.fetchall(
                "SELECT id, meeting_date FROM meetings WHERE body_slug = ?", (BODY_SLUG,)
            )
            if row["id"] in run.pilot_ids
        }
        result = replace(
            result,
            association_issues={
                day: issues
                for day, issues in result.association_issues.items()
                if day >= run.start.isoformat()
                or day in pilot_days
                or (baseline is not None and any(issue not in baseline for issue in issues))
            },
        )
        if baseline is None and result.status == "success" and result.documents_found:
            run.state["association_baseline"] = observed
        if result.association_issues:
            run.state["document_associations"].update(result.association_issues)
            for day, issues in result.association_issues.items():
                run.hold(f"meeting:{day}", f"King Philip {day}: " + "; ".join(issues))
        if result.status != "success" or not result.documents_found:
            raise ValueError(
                "; ".join(result.errors) or "Official PDF listing yielded no documents"
            )
    except Exception as exc:
        reason = f"King Philip district PDF discovery: {exc}"
        run.report["discovery"]["documents"] = {"status": "failed", "reason": reason}
        run.observe("documents", reason)
    else:
        run.report["discovery"]["documents"] = {
            "status": "success",
            "found": result.documents_found,
            "inserted": result.documents_inserted,
        }
        run.state["document_associations"] = result.association_issues
        run.state["document_gaps"] = result.coverage_gaps
        if run.state["document_baseline"] is None:
            run.state["document_baseline"] = db.fetchone(
                "SELECT COALESCE(MAX(id), 0) AS id FROM documents WHERE body_slug = ?", (BODY_SLUG,)
            )["id"]
        run.observe("documents", None)
    try:
        videos = list_videos()
        if not videos:
            raise ValueError("TelVue playlist contained no recognizable recording entries")
        for video in videos:
            insert_or_update_meeting_video(db, video.to_row())
    except Exception as exc:
        reason = f"King Philip TelVue discovery: {exc}"
        run.report["discovery"]["recordings"] = {"status": "failed", "reason": reason}
        run.observe("recordings", reason)
    else:
        run.report["discovery"]["recordings"] = {"status": "success", "found": len(videos)}
        if run.state["recording_baseline"] is None:
            run.state["recording_baseline"] = db.fetchone(
                "SELECT MAX(id) AS id FROM meeting_videos "
                "WHERE body_slug = ? AND video_provider = ?",
                (BODY_SLUG, TELVUE_PROVIDER),
            )["id"]
        run.observe("recordings", None)


def _groups(run, db):
    meetings = {
        row["meeting_date"]: row["id"]
        for row in db.fetchall(
            "SELECT id, meeting_date FROM meetings WHERE body_slug = ?", (BODY_SLUG,)
        )
    }
    documents, recordings = defaultdict(list), defaultdict(list)
    for row in db.fetchall(
        "SELECT *, body_slug AS body FROM documents WHERE body_slug = ? ORDER BY id", (BODY_SLUG,)
    ):
        day = row["meeting_date"]
        if is_subcommittee_title(f"{row['title']} {row['source_url']}"):
            continue
        if not day or not meetings.get(day) or row["meeting_id"] != meetings[day]:
            run.hold(
                f"document:{row['id']}",
                f"Document has an inconsistent meeting ID: {row['source_url']}",
            )
            continue
        try:
            date.fromisoformat(day)
        except ValueError:
            run.hold(
                f"document:{row['id']}",
                f"Document has an invalid meeting date: {row['source_url']}",
            )
            continue
        documents[day].append(row)

    recording_baseline = run.state["recording_baseline"]
    for row in db.fetchall(
        "SELECT * FROM meeting_videos WHERE body_slug = ? AND video_provider = ? ORDER BY id",
        (BODY_SLUG, TELVUE_PROVIDER),
    ):
        day = row["meeting_date"]
        if is_subcommittee_title(row["title"]):
            continue
        eligible = (
            (day and day >= run.start.isoformat())
            or meetings.get(day) in run.pilot_ids
            or (recording_baseline is not None and row["id"] > recording_baseline)
        )
        if not day or not is_kp_committee_title(row["title"]):
            if eligible:
                run.hold(
                    f"recording:{row['id']}",
                    f"Confirm the full committee and actual meeting date for {row['source_url']}",
                )
            continue
        recordings[day].append((row, eligible))
    return meetings, documents, recordings


def _meeting(run, db, day, meeting_id, documents):
    issues = run.state["document_associations"].get(day, [])
    if issues:
        run.hold(f"meeting:{day}", f"King Philip {day}: " + "; ".join(issues))
        return None, None
    for kind in ("agenda", "packet"):
        links = [row["source_url"] for row in documents if _source_kind(row) == kind]
        if len(links) > 1:
            run.hold(
                f"meeting:{day}",
                f"King Philip {day} has multiple {kind} links: " + ", ".join(links),
            )
            return None, None
    if meeting_id is None:
        db.execute("INSERT INTO meetings (body_slug, meeting_date) VALUES (?, ?)", (BODY_SLUG, day))
        db.commit()
        meeting_id = db.fetchone(
            "SELECT id FROM meetings WHERE body_slug = ? AND meeting_date = ?", (BODY_SLUG, day)
        )["id"]
    target = run.output / f"meeting-{meeting_id}.json"
    meeting = {"meeting_id": meeting_id, "body": BODY_SLUG, "meeting_date": day}
    prior = None
    if target.exists() or target.is_symlink():
        try:
            prior = load_snapshot(run.output, meeting_id)
            urls = {row["id"]: row["source_url"] for row in documents}
            if (
                prior.body != BODY_SLUG
                or prior.meeting_date != day
                or any(urls.get(item.document_id) != item.url for item in prior.document_sources)
            ):
                raise ValueError("Existing page sources conflict with current meeting association")
        except (OSError, ValueError) as exc:
            run.hold(f"meeting:{day}", f"King Philip {day}: {exc}")
            return None, None
    return meeting, prior


def _gaps(run, day, sources, prior=None):
    gaps = list(run.state["document_gaps"].get(day, []))
    if prior and prior.recording_source:
        gaps.extend(item for item in prior.coverage_gaps if item != NO_AGENDA)
    if not any(item.kind in {"agenda", "packet"} for item in sources):
        gaps.append(NO_AGENDA)
    return gaps


def _process_documents(run, db, day, meeting_id, rows, fetch, run_model):
    baseline = run.state["document_baseline"]
    if (
        day < run.start.isoformat()
        and meeting_id not in run.pilot_ids
        and not any(baseline is not None and row["id"] > baseline for row in rows)
    ):
        return
    meeting, prior = _meeting(run, db, day, meeting_id, rows)
    if not meeting:
        return
    sources = list(prior.document_sources) if prior else []
    completed = set(prior.completed_document_ids) if prior else set()
    pending = []
    for row in rows:
        key = f"document:{row['id']}"
        if row["id"] in completed:
            run.state["failures"].pop(key, None)
            run.report["sources_skipped"] += 1
        elif run.ready(key):
            pending.append(row)
    keys = [f"document:{row['id']}" for row in pending]
    if not pending or run.deferred(meeting, keys):
        return
    run_dir = run.new_run_dir()
    new_ids = []
    for row in pending:
        try:
            media = _media(row)
            if media is None:
                raise ValueError(f"Unsupported document: {row['source_url']}")
            sources.append(_prepare_source(row, media, run.output, run_dir, fetch))
        except Exception as exc:
            run.fail(f"document:{row['id']}", meeting, "document input", str(exc))
            continue
        new_ids.append(row["id"])
    if not new_ids:
        return
    try:
        recording = (
            load_recording(run.output, prior.recording_source)
            if prior and (prior.recording_source)
            else None
        )
    except (OSError, ValueError) as exc:
        for identity in new_ids:
            run.fail(f"document:{identity}", meeting, "retained transcript", str(exc))
        return
    gaps = _gaps(run, day, sources, prior)
    run.generate(run_model, meeting, sources, new_ids, gaps, run_dir, recording=recording)


def _process_recording(run, db, day, meeting_id, rows, candidates, prepare, run_model):
    if not any(eligible for _, eligible in candidates):
        return
    if len(candidates) != 1 or day > run.instant.date().isoformat():
        run.hold(
            f"recording-date:{day}",
            f"Confirm King Philip {day} recording association: "
            + ", ".join(row["source_url"] for row, _ in candidates),
        )
        return
    row = candidates[0][0]
    meeting, prior = _meeting(run, db, day, meeting_id, rows)
    if not meeting:
        return
    key = f"recording:{row['id']}"
    if prior and prior.recording_source:
        if prior.recording_source.url != row["source_url"]:
            run.hold(
                key,
                f"King Philip {day} already has a different recording; review {row['source_url']}",
            )
        else:
            run.state["failures"].pop(key, None)
            run.report["sources_skipped"] += 1
        return
    if not run.ready(key) or run.deferred(meeting, [key]):
        return
    video = MeetingVideo(
        title=row["title"],
        provider_id=row["provider_id"],
        source_url=row["source_url"],
        meeting_date=day,
        video_provider=TELVUE_PROVIDER,
    )
    run_dir = run.new_run_dir()
    run.state["media"][run_dir.name] = {
        "meeting_id": meeting["meeting_id"],
        "source_url": video.source_url,
        "processed_at": None,
    }
    run.save()
    try:
        source, segments, coverage = prepare(video, run.output, run_dir)
    except RecordingAssociationError as exc:
        run.hold(key, f"King Philip {day}: {exc}")
        return
    except Exception as exc:
        run.fail(key, meeting, "recording input", str(exc))
        return
    sources = list(prior.document_sources) if prior else []
    gaps = [*_gaps(run, day, sources), *coverage]
    run.generate(
        run_model, meeting, sources, [], gaps, run_dir, recording=(source, segments), video_key=key
    )


def send_failure_email(messages):
    subject = "King Philip daily processing needs attention"
    text = "\n".join(f"- {message}" for message in messages)
    body = (
        "<h1>King Philip daily processing needs attention</h1><ul>"
        + "".join(f"<li>{html.escape(message)}</li>" for message in messages)
        + "</ul>"
    )
    _send_email(EmailConfig.from_env(), subject, body, text)


def run_daily(
    source_db,
    output,
    *,
    start_date=None,
    pilot_ids=(),
    now=None,
    importer=run_source_import,
    list_videos=_fetch_telvue_playlist_items,
    fetch=download_pdf,
    prepare=prepare_recording,
    run_model=run_document_job_locked,
    send=None,
):
    instant = (now or datetime.now(UTC)).astimezone(EASTERN)
    day = due_date(instant)
    output = preview_location(output)
    output.mkdir(parents=True, exist_ok=True)
    with single_writer(output):
        path = output / STATE_NAME
        if path.exists() or path.is_symlink():
            state = _read_state(path)
            if start_date and state["start_date"] != start_date.isoformat():
                raise ValueError("King Philip coverage start date is already set")
            start_date = date.fromisoformat(state["start_date"])
        else:
            if not start_date or start_date > instant.date():
                raise ValueError("Provide a past or current Eastern coverage start date")
            state = {
                "start_date": start_date.isoformat(),
                "completed_day": "",
                "active_day": "",
                "document_baseline": None,
                "recording_baseline": None,
                "document_associations": {},
                "document_gaps": {},
                "failures": {},
                "dependencies": {},
                "notices": {},
                "media": {},
            }
        if day < start_date:
            return {"status": "not_due", "due_date": day.isoformat()}
        initialized = (output / "pilot.json").exists()
        local_db, settings = _open_pilot(
            source_db, output, None if initialized else start_date, pilot_ids, instant.date()
        )
        if state["completed_day"] >= day.isoformat():
            return {"status": "already_complete", "due_date": day.isoformat()}
        state["active_day"] = day.isoformat()
        run = DailyRun(output, state, instant, day, settings)
        run.save()
        with closing(get_db(str(local_db))) as db:
            _discover(run, db, local_db, importer, list_videos)
            meetings, documents, recordings = _groups(run, db)
            if "2026-10-19" in documents:
                documents["2026-10-19"] = _verified_october_packet_rows(
                    run, documents["2026-10-19"], fetch
                )
            today = instant.date().isoformat()
            for current in sorted(item for item in documents if item >= today):
                _process_documents(
                    run, db, current, meetings.get(current), documents[current], fetch, run_model
                )
            for current in sorted(recordings, reverse=True):
                _process_recording(
                    run,
                    db,
                    current,
                    meetings.get(current),
                    documents.get(current, []),
                    recordings[current],
                    prepare,
                    run_model,
                )
            for current in sorted((item for item in documents if item < today), reverse=True):
                _process_documents(
                    run, db, current, meetings.get(current), documents[current], fetch, run_model
                )
        run.media_cleanup()
        return run.finish(send)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--start-date", type=date.fromisoformat)
    parser.add_argument("--pilot-meeting-id", type=int, action="append", default=[])
    parser.add_argument("--send-alerts", action="store_true")
    args = parser.parse_args()
    try:
        report = run_daily(
            args.source_db,
            args.output,
            start_date=args.start_date,
            pilot_ids=args.pilot_meeting_id,
            send=send_failure_email if args.send_alerts else None,
        )
    except FileExistsError as exc:
        if Path(exc.filename or "").name == WRITER_MARKER:
            parser.exit(2, f"Preview writer unavailable: {exc.strerror}.\n")
        parser.exit(2, f"King Philip daily run failed: {exc}\n")
    except (KeyError, OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        parser.exit(2, f"King Philip daily run failed: {exc}\n")
    print(json.dumps(report, indent=2, ensure_ascii=True))
    if report.get("mail_error") or any(
        item["status"] == "failed" for item in report.get("discovery", {}).values()
    ):
        parser.exit(1)


if __name__ == "__main__":
    main()
