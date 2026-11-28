"""Create private Phase 3 proof pages using only synthetic external boundaries."""

import argparse
from pathlib import Path

from api.automatic_summary import load_snapshot
from pipeline.terra_runner import atomic_json
from tests.phase3_fixture import DailyFixture


def rehearse(root):
    root.mkdir(parents=True)
    fixture = DailyFixture(root)
    fixture.document("2026-11-29")
    reports = {"agenda first": fixture.run()}
    fixture.videos.append(fixture.video("2026-11-29", "201"))
    fixture.videos.append(fixture.video("2026-11-28", "202"))
    fixture.fallback = True
    reports["recording updates"] = fixture.run(2)
    fixture.document("2026-11-28")
    reports["late document"] = fixture.run(3)
    reports["duplicate"] = fixture.run(3)
    snapshots = [load_snapshot(fixture.output, identity) for identity in (1, 2)]
    assert all(len(snapshot.completed_document_ids) == 1 for snapshot in snapshots)
    assert all(snapshot.recording_source for snapshot in snapshots)
    assert reports["duplicate"]["status"] == "already_complete"
    assert len(fixture.calls) == 4
    evidence = {
        "mode": "synthetic saved-response replay; no external service calls",
        "reports": reports,
        "model_calls": len(fixture.calls),
        "meeting_urls": [f"/meetings/{snapshot.meeting_id}" for snapshot in snapshots],
    }
    atomic_json(root / "rehearsal.json", evidence)
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.exit(2, "Choose a fresh rehearsal directory.\n")
    rehearse(args.output)
    print(args.output.resolve() / "rehearsal.json")
