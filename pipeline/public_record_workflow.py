"""Local, disposable-only operator workflow. Never imported by public HTTP."""

from __future__ import annotations

import argparse
import difflib
import json
from datetime import UTC, datetime
from pathlib import Path

from api.persistent_public_records import load_record_chain
from api.public_record_actions import (
    CHECKLIST,
    ActionEvidence,
    ActionRequest,
    canonical,
    check_request,
    digest,
    replay_actions,
    source_hash,
)
from api.public_record_contract import PublicRecordContract, contract_sha256
from pipeline.public_record_migrations import (
    _persist_on_connection,
    _read_only_connection,
    _require_schema,
    _write_connection,
    assert_disposable_database,
)


class QueryAdapter:
    def __init__(self, connection):
        self.connection = connection

    def fetchall(self, sql, params=()):
        return [dict(row) for row in self.connection.execute(sql, params).fetchall()]


def _chain(connection, meeting_id):
    _require_schema(connection)
    meeting, parsed = load_record_chain(QueryAdapter(connection), meeting_id)
    events = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM public_record_actions WHERE public_meeting_id = ? ORDER BY id",
            (meeting["id"],),
        )
    ]
    selected, history, approvals = replay_actions(parsed, events)
    return meeting, parsed, selected, history, approvals


def prepare_draft(db_path, record, request_id, reason):
    """Append the initial private draft and its identified preparation event atomically."""
    record = PublicRecordContract.model_validate_json(record.model_dump_json())
    if record.publication_state != "draft" or record.record_version != 1:
        raise ValueError("prepare requires an initial draft; use revise for later versions")
    path, marker = assert_disposable_database(db_path)
    connection = _write_connection(path, marker["database_identity"])
    try:
        connection.execute("BEGIN IMMEDIATE")
        _require_schema(connection)
        existing = connection.execute(
            "SELECT payload_json FROM public_record_actions WHERE request_id=?", (request_id,)
        ).fetchone()
        if existing:
            event = ActionEvidence.model_validate_json(existing["payload_json"])
            _chain(connection, record.meeting.legacy_meeting_id)
            if (
                event.request.action != "prepare"
                or event.request.candidate_sha256 != contract_sha256(record)
                or event.request.actor != record.provenance.prepared_by
                or event.request.reason != reason
            ):
                raise ValueError("request ID was already used with different preparation content")
            connection.rollback()
            return event
        if connection.execute(
            "SELECT 1 FROM public_record_versions WHERE record_key=?", (record.record_key,)
        ).fetchone():
            raise ValueError("record already exists; use revise or repeat the original request ID")
        result = _persist_on_connection(connection, path, record)
        rid = result["record_version_id"]
        row = connection.execute(
            "SELECT public_meeting_id FROM public_record_versions WHERE id=?", (rid,)
        ).fetchone()
        request = ActionRequest(
            request_id=request_id,
            action="prepare",
            actor=record.provenance.prepared_by,
            candidate_version_id=rid,
            candidate_sha256=contract_sha256(record),
            reason=reason,
        )
        event = ActionEvidence(
            request=request,
            occurred_at=datetime.now(UTC),
            previous_action_sha256=None,
            source_set_sha256=source_hash(record),
            result_version_id=rid,
            result_sha256=contract_sha256(record),
            decision="prepare",
        )
        payload = event.model_dump(mode="json")
        connection.execute(
            "INSERT INTO public_record_actions (request_id, public_meeting_id, "
            "candidate_version_id, "
            "result_version_id, payload_json, payload_sha256) VALUES (?, ?, ?, ?, ?, ?)",
            (request_id, row["public_meeting_id"], rid, rid, canonical(payload), digest(payload)),
        )
        _chain(connection, record.meeting.legacy_meeting_id)
        connection.commit()
        return event
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def review_packet(db_path, meeting_id):
    path, _ = assert_disposable_database(db_path)
    connection = _read_only_connection(path)
    try:
        _, parsed, _, history, _ = _chain(connection, meeting_id)
        row, candidate = parsed[-1]
        data = candidate.model_dump(mode="json")
        previous = parsed[-2][1].model_dump(mode="json") if len(parsed) > 1 else {}
        return {
            "notice": "LOCAL REVIEW PACKET. Structural checks are not factual approval.",
            "candidate_version_id": row["id"],
            "candidate_sha256": contract_sha256(candidate),
            "source_set_sha256": source_hash(candidate),
            "candidate": data,
            "previous_version_diff": list(
                difflib.unified_diff(
                    json.dumps(previous, indent=2).splitlines(),
                    json.dumps(data, indent=2).splitlines(),
                    fromfile="previous",
                    tofile="candidate",
                    lineterm="",
                )
            ),
            "checklist": {key: False for key in CHECKLIST},
            "claim_citation_mapping": {
                "important_items": data["important_items"],
                **{key: data[key] for key in ("decisions", "votes", "actions", "citations")},
            },
            "recording_limit": (
                "Metadata hashes do not prove watched segments or unchanged media bytes."
            ),
            "reviewed_sources_template": [
                {
                    "source_key": s.source_key,
                    "fingerprint_sha256": s.fingerprint_sha256,
                    "url": s.source_url,
                    "locators": [
                        c.locator for c in candidate.citations if c.source_key == s.source_key
                    ]
                    or ["Completeness and identity only"],
                    "reviewed_on": None,
                }
                for s in candidate.provenance.sources
            ],
            "public_history": history,
        }
    finally:
        connection.close()


def perform_action(db_path, request: ActionRequest):
    request = ActionRequest.model_validate_json(request.model_dump_json())
    path, marker = assert_disposable_database(db_path)
    connection = _write_connection(path, marker["database_identity"])
    try:
        connection.execute("BEGIN IMMEDIATE")
        _require_schema(connection)
        if request.action == "prepare":
            raise ValueError("use prepare with an initial draft file")
        candidate_row = connection.execute(
            "SELECT * FROM public_record_versions WHERE id = ?",
            (request.candidate_version_id,),
        ).fetchone()
        if candidate_row is None:
            raise ValueError("candidate version is missing")
        candidate = PublicRecordContract.model_validate_json(candidate_row["content_json"])
        meeting, parsed, _, history, approvals = _chain(
            connection, candidate.meeting.legacy_meeting_id
        )
        repeated = connection.execute(
            "SELECT payload_json FROM public_record_actions WHERE request_id = ?",
            (request.request_id,),
        ).fetchone()
        if repeated:
            event = ActionEvidence.model_validate_json(repeated["payload_json"])
            if event.request != request:
                raise ValueError("request ID was already used with different action content")
            connection.rollback()
            return event
        if parsed[-1][0]["id"] != request.candidate_version_id:
            raise ValueError("stale candidate: expected the latest version; obtain a new packet")
        withdrawn = bool(history and history[-1]["action"] == "withdraw")
        check_request(request, candidate, has_publication=bool(history), withdrawn=withdrawn)
        if (
            request.action in {"publish", "restore"}
            and request.candidate_version_id not in approvals
        ):
            raise ValueError("publication requires a separate approval of this exact candidate")
        # Rechecks private origin metadata/content without fetching any external source.
        if request.action in {"approve", "validate", "publish", "restore"}:
            _persist_on_connection(connection, path, candidate)
        result = candidate
        result_id = candidate_row["id"]
        if request.action != "approve":
            data = (request.revision or candidate).model_dump(mode="json")
            if data["record_key"] != candidate.record_key or data[
                "meeting"
            ] != candidate.meeting.model_dump(mode="json"):
                raise ValueError("revision must preserve record and meeting identity")
            data["record_version"] = candidate.record_version + 1
            data["publication_state"] = {
                "validate": "validated",
                "publish": "published",
                "restore": "published",
                "withdraw": "withdrawn",
            }.get(request.action, "draft")
            data["provenance"]["supersedes_record_version"] = candidate.record_version
            data["provenance"]["supersession_reason"] = request.reason
            result = PublicRecordContract.model_validate(data)
            if request.action == "withdraw":
                result_id = _append_withdrawal(connection, candidate_row, result)
            else:
                result_id = _persist_on_connection(connection, path, result)["record_version_id"]
        previous = connection.execute(
            "SELECT payload_sha256 FROM public_record_actions WHERE public_meeting_id=? "
            "ORDER BY id DESC LIMIT 1",
            (meeting["id"],),
        ).fetchone()
        event = ActionEvidence(
            request=request,
            occurred_at=datetime.now(UTC),
            previous_action_sha256=previous["payload_sha256"] if previous else None,
            source_set_sha256=source_hash(candidate),
            result_version_id=result_id,
            result_sha256=contract_sha256(result),
            decision=request.action,
        )
        payload = event.model_dump(mode="json")
        connection.execute(
            "INSERT INTO public_record_actions (request_id, public_meeting_id, "
            "candidate_version_id, "
            "result_version_id, payload_json, payload_sha256) VALUES (?, ?, ?, ?, ?, ?)",
            (
                request.request_id,
                meeting["id"],
                candidate_row["id"],
                result_id,
                canonical(payload),
                digest(payload),
            ),
        )
        # Replay before commit also checks review dates and candidate/result equivalence.
        _chain(connection, candidate.meeting.legacy_meeting_id)
        connection.commit()
        return event
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _append_withdrawal(connection, candidate_row, result):
    """Copy verified immutable evidence; withdrawal must work after private-source drift."""
    from api.public_record_contract import canonical_contract_json

    fields = dict(candidate_row)
    fields.pop("id")
    fields.update(
        version_number=result.record_version,
        publication_state="withdrawn",
        content_json=canonical_contract_json(result),
        content_sha256=contract_sha256(result),
        supersedes_version_id=candidate_row["id"],
        supersession_reason=result.provenance.supersession_reason,
        created_at=datetime.now(UTC).isoformat(),
    )
    columns = ", ".join(fields)
    placeholders = ", ".join("?" for _ in fields)
    cursor = connection.execute(
        f"INSERT INTO public_record_versions ({columns}) VALUES ({placeholders})",
        tuple(fields.values()),
    )
    connection.execute(
        "INSERT INTO public_record_topics (public_record_version_id, topic_id) "
        "SELECT ?, topic_id FROM public_record_topics WHERE public_record_version_id=?",
        (cursor.lastrowid, candidate_row["id"]),
    )
    return cursor.lastrowid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="marked disposable database only")
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare", help="import an identified private draft")
    prepare.add_argument("file", type=Path)
    prepare.add_argument("--request-id", required=True)
    prepare.add_argument("--reason", required=True)
    packet = sub.add_parser("packet")
    packet.add_argument("meeting_id", type=int)
    action = sub.add_parser("action", help="apply an explicit operator request JSON")
    action.add_argument("file", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        record = PublicRecordContract.model_validate_json(args.file.read_text(encoding="utf-8"))
        if record.publication_state != "draft":
            parser.error("prepare requires a draft")
        output = prepare_draft(args.db, record, args.request_id, args.reason).model_dump(
            mode="json"
        )
    elif args.command == "packet":
        output = review_packet(args.db, args.meeting_id)
    else:
        request = ActionRequest.model_validate_json(args.file.read_text(encoding="utf-8"))
        output = perform_action(args.db, request).model_dump(mode="json")
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
