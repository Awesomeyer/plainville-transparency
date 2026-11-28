"""Explicit synthetic evidence for the offline publication rehearsal."""

from copy import deepcopy

from pipeline.automatic_publication_trial import Request, binding, digest


def fixture():
    session = {
        "board": "King Philip School Committee",
        "date": "2026-10-19",
        "session_id": "kp-2026-10-19-regular",
    }
    source = {
        "key": "recording",
        "session": deepcopy(session),
        "kind": "recording",
        "url": "https://videoplayer.telvue.com/player/test/media/1052669",
        "byte_hash": digest("synthetic recording identity"),
        "local_path": "synthetic",
        "retrieved_at": None,
        "identity_check": "unique",
    }
    return {
        "format_version": 1,
        "action_id": "initial",
        "observed_at": "2026-11-17T00:00:00Z",
        "policy_version": "approved-policy-synthetic-trial-1",
        "session": session,
        "sources": [
            source,
            {
                **deepcopy(source),
                "key": "agenda",
                "kind": "agenda",
                "url": "https://www.kingphilip.org/agenda.pdf",
            },
        ],
        "coverage": {
            "complete": False,
            "duration_seconds": 7200,
            "processed_intervals": [[5800, 7000]],
            "pages_inspected": [1, 2, 38, 40],
            "gaps": ["Synthetic partial fixture: other meeting business unprocessed."],
            "media_identity": "synthetic recording identity",
            "transcript_identity": None,
        },
        "claims": [
            claim("budget", "Synthetic budget presentation was discussed."),
            claim("unclear", "WITHHELD_SECRET: uncertain final amount."),
            claim(
                "overview",
                "WITHHELD_OVERVIEW: final amount approved.",
                kind="overview",
                dependencies=["unclear"],
            ),
        ],
        "checks": {
            "mode": "synthetic",
            "checker_version": "synthetic-checker-1",
            "input_hash": "",
            "claims": [check("budget"), check("unclear", result="unresolved"), check("overview")],
        },
        "incidents": [],
    }


def claim(identity, text=None, *, kind="presentation", dependencies=None, source="recording"):
    return {
        "id": identity,
        "text": text or f"Synthetic {identity} claim.",
        "kind": kind,
        "citations": [{"source_key": source, "locator": "01:38:29 (synthetic check)"}],
        "dependencies": dependencies or [],
        "caveats": [],
    }


def check(identity, **changes):
    return {
        "claim_id": identity,
        "result": "supported",
        "reason": "Synthetic case outcome.",
        "excerpt": "Synthetic inspected excerpt, not a source-accessing verifier.",
        "context": "Synthetic surrounding context.",
        "inspected": True,
        "support_check": True,
        "rendering_check": True,
        "integrity_check": True,
        "outcome_check": True,
        "visual_check": True,
        "requires_visual": False,
        "calculation_check": True,
        **changes,
    }


def request(data):
    data = deepcopy(data)
    data["checks"]["input_hash"] = binding(data)
    return Request.model_validate(data)


def incident(**changes):
    return {
        "source_key": "recording",
        "category": "material_error",
        "affected_claim_ids": ["budget"],
        "evidence_hash": digest("contradiction"),
        "evidence_locator": "01:38:29",
        "action": "Resolve source contradiction.",
        "status": "open",
        "observation": "none",
        **changes,
    }
