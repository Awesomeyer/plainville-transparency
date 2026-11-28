"""Offline Stage 1 decision rehearsal. No production, database or delivery adapter.

Checker results are explicitly synthetic. Hash binding proves input consistency, not truth.
Each atomic event directory contains its inputs, decision, shadow state and previews.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import time
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from api.rendering import safe_source_url

ROOT = Path(__file__).resolve().parents[1] / "tmp" / "automatic-publication-trial"
VERSION = "stage1-synthetic-1"
NOTICE = "Private trial — synthetic checks; not published or factually verified by this trial."


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Session(Strict):
    board: str = Field(min_length=1)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    session_id: str = Field(min_length=1)


class Source(Strict):
    key: str = Field(min_length=1)
    session: Session
    kind: Literal["agenda", "packet", "recording", "minutes"]
    url: str
    byte_hash: str | None = Field(pattern=r"^[0-9a-f]{64}$")
    local_path: str
    retrieved_at: str | None
    identity_check: Literal["unique", "wrong", "ambiguous", "unresolved"]


class Coverage(Strict):
    complete: bool
    duration_seconds: int | None = Field(ge=1)
    processed_intervals: list[list[int]]
    pages_inspected: list[int]
    gaps: list[str]
    media_identity: str | None
    transcript_identity: str | None

    @model_validator(mode="after")
    def intervals_valid(self):
        end = 0
        for interval in self.processed_intervals:
            if (
                len(interval) != 2
                or interval[0] < end
                or interval[1] <= interval[0]
                or self.duration_seconds is None
                or interval[1] > self.duration_seconds
            ):
                raise ValueError("invalid/overlapping coverage intervals")
            end = interval[1]
        if any(page < 1 for page in self.pages_inspected):
            raise ValueError("invalid page")
        if not self.complete and not self.gaps:
            raise ValueError("partial coverage requires gaps")
        if self.complete and self.gaps:
            raise ValueError("complete coverage cannot have gaps")
        if self.complete and self.duration_seconds is not None:
            if self.processed_intervals != [[0, self.duration_seconds]]:
                raise ValueError("complete recording requires full interval")
        return self


class Citation(Strict):
    source_key: str
    locator: str = Field(min_length=1)


class Claim(Strict):
    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    kind: Literal["headline", "overview", "agenda", "presentation", "outcome", "calculation"]
    citations: list[Citation] = Field(min_length=1)
    dependencies: list[str]
    caveats: list[str]


class Check(Strict):
    claim_id: str
    result: Literal["supported", "unsupported", "unresolved"]
    reason: str = Field(min_length=1)
    excerpt: str = Field(min_length=1)
    context: str = Field(min_length=1)
    inspected: bool
    support_check: bool
    rendering_check: bool
    integrity_check: bool
    # Explicit gates; supported alone is insufficient for these claim types.
    outcome_check: bool
    visual_check: bool
    requires_visual: bool
    calculation_check: bool


class Checks(Strict):
    mode: Literal["synthetic"]
    checker_version: str = Field(min_length=1)
    input_hash: str
    claims: list[Check]


class Incident(Strict):
    source_key: str
    category: Literal["material_error", "wrong_meeting", "source_failure"]
    affected_claim_ids: list[str]
    evidence_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    evidence_locator: str = Field(min_length=1)
    action: str = Field(min_length=1)
    status: Literal["open", "resolved"]
    # Distinct consecutive observations; success clears the failure streak.
    observation: Literal["failure", "success", "none"]


class Request(Strict):
    format_version: Literal[1]
    action_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    observed_at: str
    policy_version: str = Field(min_length=1)
    session: Session
    sources: list[Source]
    coverage: Coverage
    claims: list[Claim]
    checks: Checks
    incidents: list[Incident]

    @model_validator(mode="after")
    def identities(self):
        utc_time(self.observed_at)
        date.fromisoformat(self.session.date)
        if self.session.board not in {
            "King Philip School Committee",
            "Plainville School Committee",
            "Select Board",
            "Planning Board",
        }:
            raise ValueError("unsupported trial board")
        if len(self.claims) > 100:
            raise ValueError("Stage 1 limit: 100 claims per candidate")
        for values in (
            [s.key for s in self.sources],
            [c.id for c in self.claims],
            [c.claim_id for c in self.checks.claims],
        ):
            if len(set(values)) != len(values):
                raise ValueError("duplicate identity")
        if set(c.claim_id for c in self.checks.claims) - set(c.id for c in self.claims):
            raise ValueError("check references absent claim")
        if len({(i.source_key, i.category) for i in self.incidents}) != len(self.incidents):
            raise ValueError("duplicate incident in observation")
        if self.checks.input_hash != binding(self):
            raise ValueError("stale or mismatched input checks")
        return self


def utc_time(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timezone required")
    return parsed.astimezone(UTC)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode()
    ).hexdigest()


def binding(request):
    data = request.model_dump(mode="json") if isinstance(request, Request) else request.copy()
    # All decision-affecting inputs, including incident evidence, are check-bound.
    checks = data.pop("checks", {})
    data["checker_identity"] = {key: checks.get(key) for key in ("mode", "checker_version")}
    return digest(data)


def _source_ok(source, session):
    return (
        source.session == session
        and source.identity_check == "unique"
        and safe_source_url(source.url) is not None
    )


def decide(request: Request, prior=None):
    """Pure deterministic decision over synthetic checks and a verified prior shadow state."""
    if prior and prior["session"] != request.session.model_dump():
        raise ValueError("run belongs to another meeting/session")
    if prior and utc_time(request.observed_at) < utc_time(prior["observed_at"]):
        raise ValueError("observations must not go backwards")
    sources = {s.key: s for s in request.sources}
    claims = {c.id: c for c in request.claims}
    checks = {c.claim_id: c for c in request.checks.claims}
    withheld = {}
    eligible = set()

    def qualifies(claim_id, trail):
        if claim_id in eligible:
            return True
        if claim_id in withheld:
            return False
        if claim_id not in claims:
            return False
        claim = claims[claim_id]
        reason = None
        check = checks.get(claim_id)
        if claim_id in trail:
            reason = "dependency cycle"
        elif not check or check.result != "supported":
            reason = check.reason if check else "missing independent synthetic check"
        elif not all(
            (check.inspected, check.support_check, check.rendering_check, check.integrity_check)
        ):
            reason = "unchecked evidence/support/rendering/integrity"
        elif check.requires_visual and not check.visual_check:
            reason = "visual evidence unread"
        elif any(
            c.source_key not in sources or not _source_ok(sources[c.source_key], request.session)
            for c in claim.citations
        ):
            reason = "source identity or URL rejected"
        elif claim.kind == "outcome" and (
            not check.outcome_check
            or not any(
                sources[c.source_key].kind in {"recording", "minutes"} for c in claim.citations
            )
        ):
            reason = "outcome disposition/amendment/vote/assignment not established"
        elif claim.kind == "calculation" and (
            not check.calculation_check or not claim.dependencies
        ):
            reason = "calculation or cited inputs unchecked"
        elif claim.kind in {"headline", "overview"} and not claim.dependencies:
            reason = "summary requires explicit checked claim dependencies"
        elif any(not qualifies(dep, trail | {claim_id}) for dep in claim.dependencies):
            reason = "missing, withheld or cyclic dependency"
        if reason:
            withheld[claim_id] = reason
            return False
        eligible.add(claim_id)
        return True

    for claim_id in claims:
        qualifies(claim_id, set())

    old_visible = prior["visible"] if prior else []
    blocked_sources = set(prior["blocked_sources"] if prior else [])
    blocked_ids = set(prior["blocked_ids"] if prior else [])
    incidents = json.loads(json.dumps(prior["incidents"] if prior else {}))
    notifications = []
    suppressed = False
    for item in request.incidents:
        source = sources.get(item.source_key)
        if not source or safe_source_url(source.url) is None:
            raise ValueError("incident requires an official safe evidence source")
        if item.category == "source_failure" and not _source_ok(source, request.session):
            raise ValueError("source-failure incident requires a matched source")
        # A material incident can establish that a previously accepted session mapping
        # was wrong. Requiring that bad mapping to stay 'unique' would prevent suppression.
        known_ids = set(claims) | {c["id"] for c in old_visible}
        if set(item.affected_claim_ids) - known_ids:
            raise ValueError("incident references unknown claim")
        incident_id = digest([request.session.model_dump(), item.source_key, item.category])
        old = incidents.get(incident_id, {})
        failures = list(old.get("failures", []))
        if item.observation == "success":
            failures = []
        elif item.observation == "failure":
            observation_time = utc_time(request.observed_at).isoformat()
            if observation_time not in failures:
                failures.append(observation_time)
        trigger = item.category != "source_failure" or (
            len(failures) >= 3
            and (utc_time(failures[-1]) - utc_time(failures[0])).total_seconds() >= 86400
        )
        if item.category in {"material_error", "wrong_meeting"} and item.status == "open":
            affected = set(item.affected_claim_ids)
            if not affected:
                affected = {c["id"] for c in old_visible} | set(claims)
                blocked_sources.update(sources)
            blocked_ids.update(affected)
            # Conservative source quarantine prevents renamed claims evading suppression.
            blocked_sources.add(item.source_key)
            for claim in [*old_visible, *(c.model_dump() for c in request.claims)]:
                if claim["id"] in affected:
                    blocked_sources.update(c["source_key"] for c in claim["citations"])
            suppressed = bool(old_visible) or suppressed
        material = digest(
            [sorted(item.affected_claim_ids), item.evidence_hash, item.action, item.status]
        )
        notify = (trigger and item.status == "open") or (
            item.status == "resolved" and old.get("notified_hash") is not None
        )
        changed = notify and old.get("notified_hash") != material
        record = {
            "category": item.category,
            "source_key": item.source_key,
            "affected_claim_ids": sorted(item.affected_claim_ids),
            "evidence_hash": item.evidence_hash,
            "evidence_locator": item.evidence_locator,
            "action": item.action,
            "status": item.status,
            "failures": failures,
            "triggered": trigger,
            "trigger_reason": (
                "immediate material incident"
                if item.category != "source_failure"
                else "proposed three consecutive failures over 24h"
            ),
            "notified_hash": material if changed else old.get("notified_hash"),
        }
        incidents[incident_id] = record
        if changed:
            notifications.append({"incident_id": incident_id, **record})

    def blocked(claim):
        return claim["id"] in blocked_ids or any(
            c["source_key"] in blocked_sources for c in claim["citations"]
        )

    for claim_id in list(eligible):
        if blocked(claims[claim_id].model_dump()):
            eligible.remove(claim_id)
            withheld[claim_id] = "material-error quarantine; no automatic restoration"
    # Quarantine must propagate through headline/overview and calculations, too.
    changed = True
    while changed:
        changed = False
        for claim_id in list(eligible):
            if any(dep not in eligible for dep in claims[claim_id].dependencies):
                eligible.remove(claim_id)
                withheld[claim_id] = "quarantined dependency"
                changed = True

    # Recheck prior input/source binding before retaining any older generated claim.
    safe_old = [c for c in old_visible if not blocked(c)]
    current_sources = {s.key: s.model_dump() for s in request.sources}
    if prior and (
        prior["policy_version"] != request.policy_version
        or prior["checker_version"] != request.checks.checker_version
    ):
        safe_old = []
    if prior:
        safe_old = [
            c
            for c in safe_old
            if all(
                current_sources.get(cite["source_key"]) == prior["sources"].get(cite["source_key"])
                for cite in c["citations"]
            )
        ]
    safe_old_ids = {c["id"] for c in safe_old}
    while any(set(c["dependencies"]) - safe_old_ids for c in safe_old):
        safe_old = [c for c in safe_old if not set(c["dependencies"]) - safe_old_ids]
        safe_old_ids = {c["id"] for c in safe_old}

    visible = [c.model_dump() for c in request.claims if c.id in eligible]
    retained = False
    if not visible and safe_old:
        visible = safe_old
        retained = True
    if suppressed:
        decision = "would_suppress"
    elif not visible:
        decision = "would_withhold"
    elif withheld or not request.coverage.complete:
        decision = "would_publish_partial"
    else:
        decision = "would_publish"
    return {
        "engine": VERSION,
        "session": request.session.model_dump(),
        "observed_at": request.observed_at,
        "policy_version": request.policy_version,
        "checker_version": request.checks.checker_version,
        "input_hash": binding(request),
        "decision": decision,
        "included": [c["id"] for c in visible],
        "withheld": withheld,
        "retained_prior": retained,
        "visible": visible,
        "sources": current_sources,
        "blocked_sources": sorted(blocked_sources),
        "blocked_ids": sorted(blocked_ids),
        "incidents": incidents,
        "notifications": notifications,
        "coverage": prior["coverage"] if retained else request.coverage.model_dump(),
    }


def render(state, query=None):
    """Detail and search use the exact same eligible shadow state, never rejected inputs."""
    esc = html.escape
    session = state["session"]
    parts = [
        "<!doctype html><html lang='en'><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        "<title>Private publication trial</title><style>",
        "body{font:18px/1.6 system-ui;max-width:56rem;margin:2rem auto;padding:0 1rem;"
        "overflow-wrap:anywhere}aside{padding:1rem;background:#fff1c2}"
        "article{border-top:1px solid #ddd;padding:1rem 0}a{color:#164b85}",
        "</style><aside>" + esc(NOTICE) + "</aside>",
        f"<h1>{esc(session['board'])} · {esc(session['date'])}</h1>",
    ]
    for source in state["sources"].values():
        if _source_ok(Source.model_validate(source), Session.model_validate(session)):
            label = "Agenda" if source["kind"] == "agenda" else f"Official {source['kind']}"
            parts.append(f'<p><a href="{esc(source["url"], quote=True)}">{esc(label)}</a></p>')
    parts.append("<h2>Coverage</h2>")
    coverage = state["coverage"]
    parts.append(
        "<p>"
        + (
            "Complete synthetic fixture coverage."
            if coverage["complete"]
            else "Partial coverage; only supported portions appear."
        )
        + "</p>"
    )
    for gap in coverage["gaps"]:
        parts.append(f"<p>{esc(gap)}</p>")
    if state["withheld"]:
        parts.append("<p>Some candidate claims were withheld. Unresolved coverage remains.</p>")
    if not state["visible"]:
        parts.append("<p>Coverage pending. Official sources only.</p>")
    for heading, kinds in (
        ("Meeting updates", {"headline", "overview", "presentation", "outcome", "calculation"}),
        ("Agenda notes", {"agenda"}),
    ):
        parts.append(f"<h2>{heading}</h2>")
        for claim in state["visible"]:
            if claim["kind"] not in kinds or (
                query is not None and query.casefold() not in claim["text"].casefold()
            ):
                continue
            parts.append(f"<article><p>{esc(claim['text'])}</p>")
            for cite in claim["citations"]:
                source = state["sources"][cite["source_key"]]
                parts.append(
                    f'<a href="{esc(source["url"], quote=True)}">{esc(cite["locator"])}</a> '
                )
            parts.extend(f"<p>{esc(caveat)}</p>" for caveat in claim["caveats"])
            parts.append("</article>")
    return "\n".join([*parts, "</html>"])


def email_preview(state, incident):
    """Plain-text .eml artifact, intentionally without a recipient or transport."""
    session = state["session"]
    source = state["sources"][incident["source_key"]]
    # Header values are single-line; body never includes withheld claim text.
    subject = re.sub(
        r"[\r\n]+",
        " ",
        f"Plainville coverage needs attention — {session['board']}, {session['date']}",
    )
    return (
        f"Subject: {subject}\nContent-Type: text/plain; charset=utf-8\n\n{NOTICE}\n"
        f"What happened: {incident['category']} ({incident['status']}).\n"
        f"Public impact (simulated): {state['decision']}; "
        f"{len(state['visible'])} supported claims remain.\n"
        f"Evidence: {source['url']} — {incident['evidence_locator']}\n"
        f"Needed from you: {incident['action']}\n"
        "Review: local event decision.json and preview.html. Delivery disabled.\n"
    )


def artifacts(request, state, previous_hash):
    data = request.model_dump(mode="json")
    return {
        "manifest.json": {
            "notice": NOTICE,
            "engine": VERSION,
            "action_id": request.action_id,
            "run_id": digest([request.session.model_dump(), request.action_id]),
            "observed_at": request.observed_at,
            "session": data["session"],
            "sources": data["sources"],
            "policy_version": request.policy_version,
            "checker_version": request.checks.checker_version,
            "processing": "offline synthetic decision mechanics only",
        },
        "coverage.json": state["coverage"],
        "candidate.json": data["claims"],
        "checks.json": data["checks"],
        "decision.json": {
            k: v for k, v in state.items() if k not in {"visible", "sources", "coverage"}
        },
        "exceptions.json": state["incidents"],
        "metrics.json": {
            "ready_at": request.observed_at,
            "discovered_at": None,
            "processing_delay_seconds": None,
            "cost": None,
            "usage": None,
            "attempts": 1,
            "retries": None,
            "failure_outcomes": state["withheld"],
            "human_actions": 0,
            "mode": "synthetic",
            "delivery_enabled": False,
        },
        "preview.html": render(state),
        "search.html": render(state, ""),
        "state.json": state,
        "request.json": data,
        "chain.json": {"previous_hash": previous_hash, "engine": VERSION},
        **{
            f"exception-{i['incident_id']}.eml": email_preview(state, i)
            for i in state["notifications"]
        },
    }


def _regular(path):
    if path.is_symlink() or path.stat().st_nlink != 1 or not path.is_file():
        raise ValueError("trial artifacts must be regular unlinked files")


def _read_json(path):
    _regular(path)

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def _location(run_dir):
    # Restrict ALL writes to the ignored local trial tree. Refuse linked ancestors.
    run_dir = Path(run_dir).absolute()
    if not run_dir.resolve().is_relative_to(ROOT.resolve()) or run_dir.resolve() == ROOT.resolve():
        raise ValueError("run directory must be below tmp/automatic-publication-trial")
    for part in [run_dir, *run_dir.parents]:
        if part.exists() and (part.is_symlink() or part.is_junction()):
            raise ValueError("linked run directory refused")
    return run_dir


def history(run_dir, *, recover_pending=False):
    """Replay and compare every artifact; corrupt history never becomes fallback content."""
    run_dir = _location(run_dir)
    previous_hash = None
    prior = None
    events = []
    if not run_dir.exists():
        return events, previous_hash
    anchor = _read_json(run_dir / "head.json")
    if (
        not isinstance(anchor, dict)
        or set(anchor) != {"count", "hash"}
        or type(anchor["count"]) is not int
        or anchor["count"] < 0
        or (
            anchor["hash"] is not None
            and (
                not isinstance(anchor["hash"], str)
                or re.fullmatch(r"[0-9a-f]{64}", anchor["hash"]) is None
            )
        )
    ):
        raise ValueError("malformed trial head")
    seals = [None]
    entries = sorted(p for p in run_dir.iterdir() if p.name != "head.json")
    for entry in entries:
        if entry.is_junction():
            raise ValueError("linked history refused")
        if entry.name.startswith(".staging-") and entry.is_dir() and not entry.is_symlink():
            continue  # interrupted, uncommitted staging is never eligible
        if entry.name != f"{len(events) + 1:06d}" or not entry.is_dir() or entry.is_symlink():
            raise ValueError("unexpected/gapped trial history")
        request = Request.model_validate(_read_json(entry / "request.json"))
        state = decide(request, prior)
        expected = artifacts(request, state, previous_hash)
        if {p.name for p in entry.iterdir()} != set(expected) | {"seal.json"}:
            raise ValueError("incomplete or extra trial artifacts")
        for name, value in expected.items():
            path = entry / name
            _regular(path)
            actual = (
                path.read_text(encoding="utf-8") if isinstance(value, str) else _read_json(path)
            )
            if actual != value:
                raise ValueError(f"corrupt trial artifact: {name}")
        seal = digest(expected)
        if _read_json(entry / "seal.json") != {"hash": seal}:
            raise ValueError("corrupt trial seal")
        events.append((request, state, entry))
        prior, previous_hash = state, seal
        seals.append(seal)
    expected_anchor = {"count": len(events), "hash": previous_hash}
    if anchor != expected_anchor:
        # A crash after the atomic event rename but before the head update can leave
        # exactly one complete event. Only a full verified replay may finalize it.
        pending = bool(events) and anchor == {"count": len(events) - 1, "hash": seals[-2]}
        if not (recover_pending and pending):
            raise ValueError("trial head mismatch; truncated or interrupted history")
    return events, previous_hash


def _write_head(run_dir, count, seal):
    stage = run_dir / f".staging-head-{uuid.uuid4().hex}"
    stage.mkdir()
    try:
        with (stage / "head.json").open("x", encoding="utf-8") as stream:
            json.dump({"count": count, "hash": seal}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stage / "head.json", run_dir / "head.json")
    finally:
        shutil.rmtree(stage)


def run(request: Request, run_dir):
    run_dir = _location(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    if not any(run_dir.iterdir()):
        _write_head(run_dir, 0, None)
    events, previous_hash = history(run_dir, recover_pending=True)
    _write_head(run_dir, len(events), previous_hash)
    for old, state, entry in events:
        if old.action_id == request.action_id:
            if old != request:
                raise ValueError("action identity reused with different inputs")
            return entry, state
    state = decide(request, events[-1][1] if events else None)
    bundle = artifacts(request, state, previous_hash)
    stage = run_dir / f".staging-{uuid.uuid4().hex}"
    target = run_dir / f"{len(events) + 1:06d}"
    stage.mkdir()
    try:
        for name, value in {**bundle, "seal.json": {"hash": digest(bundle)}}.items():
            with (stage / name).open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(
                    value
                    if isinstance(value, str)
                    else json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
                )
                stream.flush()
                os.fsync(stream.fileno())
        # A single directory rename commits inputs, decision, state and outputs together.
        for attempt in range(6):
            if target.exists():
                raise ValueError("concurrent action; retry from verified history")
            try:
                stage.rename(target)
                break
            except PermissionError:
                # Windows file scanners can briefly hold freshly closed artifacts.
                # A persistent denial remains an error, never a partial commit.
                if attempt == 5:
                    raise
                time.sleep(0.05 * 2**attempt)
        _write_head(run_dir, len(events) + 1, digest(bundle))
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return target, state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        request = Request.model_validate(_read_json(args.request))
        path, state = run(request, args.run_dir)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Trial refused: {exc}\n")
    print(
        json.dumps(
            {"event": str(path), "decision": state["decision"], "notice": NOTICE},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
