"""Synthetic human attestations only; never factual review by Greg."""

from datetime import UTC, datetime
from uuid import uuid4

from api.public_record_actions import CHECKLIST, ActionRequest
from pipeline.public_record_workflow import perform_action, review_packet


def action_request(path, action, **changes):
    packet = review_packet(path, 177)
    data = dict(
        request_id=str(uuid4()),
        action=action,
        actor="SIMULATED reviewer - test only",
        human_attested=True,
        candidate_version_id=packet["candidate_version_id"],
        candidate_sha256=packet["candidate_sha256"],
        reason="Synthetic fixture action",
    )
    if action == "approve":
        data["checklist"] = dict.fromkeys(CHECKLIST, True)
        data["reviewed_sources"] = [
            {**source, "reviewed_on": datetime.now(UTC).date().isoformat()}
            for source in packet["reviewed_sources_template"]
        ]
    data.update(changes)
    return ActionRequest.model_validate(data)


def act(path, action, **changes):
    return perform_action(path, action_request(path, action, **changes))


def approve_and_publish(path):
    act(path, "approve")
    return act(
        path, "publish", public_note="Synthetic reviewed publication.", public_note_approved=True
    )
