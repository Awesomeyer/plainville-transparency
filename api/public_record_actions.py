"""Strict action evidence and read-only replay. No operator or pipeline imports."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from typing import Literal

from pydantic import Field, field_validator

from api.public_record_contract import ContractModel, PublicRecordContract, contract_sha256

CHECKLIST = ("identity", "narrative_and_claims", "locators_and_certainty", "limits_and_disclosure")
HUMAN_ACTIONS = {"approve", "request_changes", "publish", "withdraw", "restore"}


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def source_hash(record) -> str:
    return digest(
        sorted(
            (s.source_key, s.fingerprint_kind, s.fingerprint_sha256)
            for s in record.provenance.sources
        )
    )


def editorial(record) -> dict:
    data = record.model_dump(mode="json")
    for key in ("record_version", "publication_state"):
        data.pop(key)
    for key in ("supersedes_record_version", "supersession_reason"):
        data["provenance"].pop(key)
    return data


class ReviewedSource(ContractModel):
    source_key: str
    fingerprint_sha256: str
    url: str
    locators: tuple[str, ...] = Field(min_length=1)
    reviewed_on: date


class ActionRequest(ContractModel):
    request_id: str = Field(min_length=1)
    action: Literal[
        "prepare",
        "revise",
        "correct",
        "validate",
        "request_changes",
        "approve",
        "publish",
        "withdraw",
        "restore",
    ]
    actor: str = Field(min_length=1)
    human_attested: bool = False
    candidate_version_id: int = Field(gt=0)
    candidate_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason: str = Field(min_length=1)
    public_note: str = ""
    public_note_approved: bool = False
    checklist: dict[str, bool] = Field(default_factory=dict)
    reviewed_sources: tuple[ReviewedSource, ...] = ()
    review_notes: str = ""
    revision: PublicRecordContract | None = None


class ActionEvidence(ContractModel):
    request: ActionRequest
    occurred_at: datetime
    previous_action_sha256: str | None
    source_set_sha256: str
    result_version_id: int
    result_sha256: str
    decision: str

    @field_validator("occurred_at")
    @classmethod
    def utc_required(cls, value):
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("action timestamp must be UTC")
        return value


def check_request(request, candidate, *, has_publication=False, withdrawn=False):
    if request.candidate_sha256 != contract_sha256(candidate):
        raise ValueError("candidate hash changed; obtain a new review packet")
    if request.action in HUMAN_ACTIONS and not request.human_attested:
        raise ValueError("explicit named human attestation is required")
    if request.public_note and not (request.public_note_approved and request.human_attested):
        raise ValueError("public note requires separate human approval")
    action = request.action
    state = candidate.publication_state
    if action == "prepare" and (state != "draft" or candidate.record_version != 1):
        raise ValueError("prepare requires an initial draft")
    if action == "validate" and state != "draft":
        raise ValueError("validate requires a draft")
    if action in {"approve", "publish", "restore"} and state != "validated":
        raise ValueError(f"{action} requires a validated candidate")
    if action == "request_changes" and state != "validated":
        raise ValueError("request changes requires a validated candidate")
    if action == "correct" and not has_publication:
        raise ValueError("correction requires a prior publication")
    if action == "withdraw" and (not has_publication or withdrawn):
        raise ValueError("withdraw requires an effective publication")
    if action == "restore" and not withdrawn:
        raise ValueError("restore requires an effective withdrawal")
    if action == "publish" and withdrawn:
        raise ValueError("use restore after withdrawal with fresh approval")
    if action in {"withdraw", "restore"} or (action == "publish" and has_publication):
        if not request.public_note:
            raise ValueError(
                "withdrawal, correction and restoration require an approved public note"
            )
    if request.revision is not None and action not in {"revise", "correct", "request_changes"}:
        raise ValueError("this action cannot change editorial content")
    if action == "approve":
        if set(request.checklist) != set(CHECKLIST) or not all(request.checklist.values()):
            raise ValueError("all factual review checklist items must be explicitly completed")
        observed = {s.source_key: s for s in request.reviewed_sources}
        if len(observed) != len(request.reviewed_sources) or set(observed) != {
            s.source_key for s in candidate.provenance.sources
        }:
            raise ValueError("review must identify every source exactly once")
        for source in candidate.provenance.sources:
            review = observed[source.source_key]
            expected_locators = {
                c.locator for c in candidate.citations if c.source_key == source.source_key
            }
            if (
                review.fingerprint_sha256 != source.fingerprint_sha256
                or review.url != source.source_url
                or not expected_locators.issubset(review.locators)
            ):
                raise ValueError(f"reviewed source or locator mismatch: {source.source_key}")


def replay_actions(parsed, action_rows):
    """Return effective publication, public history, approval map; raise on inconsistency."""
    versions = {row["id"]: record for row, record in parsed}
    rows = {row["id"]: row for row, _ in parsed}
    positions = {row["id"]: n for n, (row, _) in enumerate(parsed)}
    approvals = {}
    covered = set()
    history = []
    effective = None
    has_publication = False
    withdrawn = False
    last_position = -1
    last_time = None
    previous_hash = None
    for raw in action_rows:
        event = ActionEvidence.model_validate_json(raw["payload_json"])
        request = event.request
        cid, rid = request.candidate_version_id, event.result_version_id
        if (
            event.previous_action_sha256 != previous_hash
            or digest(event.model_dump(mode="json")) != raw["payload_sha256"]
            or request.request_id != raw["request_id"]
            or cid != raw["candidate_version_id"]
            or rid != raw["result_version_id"]
            or cid not in versions
            or rid not in versions
            or raw["public_meeting_id"] != rows[cid]["public_meeting_id"]
        ):
            raise ValueError("invalid action identity or digest")
        candidate, result = versions[cid], versions[rid]
        if (
            positions[cid] < last_position
            or (last_time is not None and event.occurred_at < last_time)
            or event.source_set_sha256 != source_hash(candidate)
            or event.result_sha256 != contract_sha256(result)
            or event.decision != request.action
        ):
            raise ValueError("stale or inconsistent action evidence")
        check_request(request, candidate, has_publication=has_publication, withdrawn=withdrawn)
        if request.action == "prepare":
            if rid != cid or positions[cid] != 0 or last_position != -1:
                raise ValueError("prepare must be the first action on the initial draft")
        elif request.action == "approve":
            if rid != cid:
                raise ValueError("approval must bind the unchanged candidate")
            if any(s.reviewed_on > event.occurred_at.date() for s in request.reviewed_sources):
                raise ValueError("review date cannot be in the future")
            approvals[cid] = event
        else:
            expected_state = {
                "validate": "validated",
                "publish": "published",
                "restore": "published",
                "withdraw": "withdrawn",
            }.get(request.action, "draft")
            if (
                positions[rid] != positions[cid] + 1
                or rid in covered
                or result.provenance.supersession_reason != request.reason
                or result.publication_state != expected_state
            ):
                raise ValueError("action must append its immediate successor")
            reference = request.revision or candidate
            if editorial(result) != editorial(reference):
                raise ValueError("action changed editorial content outside its reviewed input")
            if request.action in {"publish", "restore"}:
                if cid not in approvals:
                    raise ValueError("publication lacks exact candidate approval")
                has_publication, withdrawn, effective = True, False, rid
                history.append(
                    {
                        "action": request.action,
                        "date": event.occurred_at.isoformat(),
                        "note": request.public_note,
                        "reviewed_at": approvals[cid].occurred_at.isoformat(),
                    }
                )
            elif request.action == "withdraw":
                withdrawn, effective = True, None
                history.append(
                    {
                        "action": "withdraw",
                        "date": event.occurred_at.isoformat(),
                        "note": request.public_note,
                    }
                )
            covered.add(rid)
        last_position, last_time = positions[rid], event.occurred_at
        previous_hash = raw["payload_sha256"]
    if any(
        r.publication_state in {"published", "withdrawn", "superseded"} and row["id"] not in covered
        for row, r in parsed
    ):
        raise ValueError("public state lacks valid action evidence")
    return effective, history, approvals
