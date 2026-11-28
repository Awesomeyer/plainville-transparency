"""Create a fresh private Stage 1 proof directory; no transport or database adapters."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
from pathlib import Path

from pipeline.automatic_publication_trial import ROOT, digest, render, run
from tests.trial_test_support import check, claim, fixture, incident, request


def _save_case(output, name, data, expected, prior_data=None):
    directory = output / name
    if prior_data:
        run(request(prior_data), directory)
    path, state = run(request(data), directory)
    assert state["included"] == expected, (name, state["included"], expected)
    assert "WITHHELD_SECRET" not in (path / "preview.html").read_text(encoding="utf-8")
    assert "WITHHELD_SECRET" not in render(state, "WITHHELD_SECRET")
    return {
        "case": name,
        "event": str(path.relative_to(output)),
        "decision": state["decision"],
        "included": state["included"],
        "withheld": state["withheld"],
        "notifications": len(state["notifications"]),
    }


def rehearse(output):
    output = Path(output).absolute()
    if output.exists():
        raise ValueError("use a new run directory")
    if not output.resolve().is_relative_to(ROOT.resolve()) or output.resolve() == ROOT.resolve():
        raise ValueError("output must be a fresh directory below the trial root")
    # Let the engine's path guard check linked ancestors before writing anything.
    from pipeline.automatic_publication_trial import _location

    _location(output)
    output.mkdir(parents=True)
    results = []
    data = fixture()
    results.append(_save_case(output, "01-independent-coverage", data, ["budget"]))

    data = fixture()
    data["claims"] = [claim("agenda", kind="agenda", source="agenda")]
    data["checks"]["claims"] = [check("agenda")]
    results.append(_save_case(output, "02-agenda-only", data, ["agenda"]))

    data = fixture()
    data["claims"] += [claim("headline", kind="headline", dependencies=["overview"])]
    data["checks"]["claims"] += [check("headline")]
    results.append(_save_case(output, "03-unclear-amendment", data, ["budget"]))

    data = fixture()
    data["checks"]["claims"][0]["result"] = "unresolved"
    results.append(_save_case(output, "04-all-uncertain", data, []))

    data = fixture()
    data["sources"][0]["session"]["date"] = "2026-10-20"
    results.append(_save_case(output, "05-wrong-session", data, []))

    data = fixture()
    data["checks"]["claims"][0].update(requires_visual=True, visual_check=False)
    results.append(_save_case(output, "06-unread-slide", data, []))

    data = fixture()
    results.append(_save_case(output, "07-unprocessed-intervals", data, ["budget"]))

    data = fixture()
    data["claims"] = [
        claim("motion", "Synthetic motion passed as amended for $25,000.", kind="outcome"),
        claim("vote", "WITHHELD_SECRET: uncertain roll-call count.", kind="outcome"),
    ]
    data["checks"]["claims"] = [check("motion"), check("vote", outcome_check=False)]
    results.append(_save_case(output, "08-supported-motion-uncertain-votes", data, ["motion"]))

    data = fixture()
    data["checks"]["claims"][1].update(
        result="unsupported", reason="Synthetic minutes/recording conflict."
    )
    results.append(_save_case(output, "09-conflicting-minutes", data, ["budget"]))

    prior = fixture()
    data = fixture()
    data["action_id"] = "rejected-update"
    data["checks"]["claims"] = []
    results.append(_save_case(output, "10-preserve-earlier", data, ["budget"], prior))

    data = fixture()
    data["action_id"] = "material-error"
    data["incidents"] = [incident()]
    results.append(_save_case(output, "11-suppress-error", data, [], prior))
    run_dir = output / "11-suppress-error"
    path, state = run(request(data), run_dir)
    assert len(list(path.glob("*.eml"))) == 1
    retry_path, retry_state = run(request(data), run_dir)
    assert retry_path == path and retry_state == state
    data["action_id"] = "repeat-observation"
    data["observed_at"] = "2026-11-17T01:00:00Z"
    path, state = run(request(data), run_dir)
    assert not list(path.glob("*.eml"))
    results.append(
        {
            "case": "12-retry-and-repeat",
            "event": str(path.relative_to(output)),
            "notifications": len(state["notifications"]),
            "included": state["included"],
        }
    )
    data["action_id"] = "later-draft"
    data["incidents"] = []
    path, state = run(request(data), run_dir)
    assert state["included"] == []
    results.append(
        {
            "case": "13-no-auto-restoration",
            "event": str(path.relative_to(output)),
            "included": state["included"],
        }
    )

    data = fixture()
    data["action_id"] = "source-changed"
    data["sources"][0]["byte_hash"] = digest("changed source")
    data["checks"]["claims"] = []
    results.append(_save_case(output, "14-source-drift", data, [], prior))

    data = fixture()
    data["claims"][0]["dependencies"] = ["missing"]
    results.append(_save_case(output, "15-broken-dependencies", data, []))

    # Test fake scheduled observations without waiting or creating a scheduled task.
    data = fixture()
    data["incidents"] = [
        incident(category="source_failure", affected_claim_ids=[], observation="failure")
    ]
    notices = []
    for index, time in enumerate(
        (
            "2026-11-17T00:00:00Z",
            "2026-11-17T12:00:00Z",
            "2026-11-18T00:00:00Z",
            "2026-11-19T00:00:00Z",
        )
    ):
        data.update(action_id=f"failure-{index}", observed_at=time)
        path, state = run(request(data), output / "16-source-failure-fake-clock")
        notices.append(len(state["notifications"]))
    assert notices == [0, 0, 1, 0]
    results.append(
        {
            "case": "16-source-failure-fake-clock",
            "notifications_by_observation": notices,
            "event": str(path.relative_to(output)),
        }
    )

    # Same mechanics across four boards; these synthetic cases qualify no real source/board.
    boards = ("Select Board", "Plainville School Committee", "Planning Board")
    for index, board in enumerate(boards):
        data = fixture()
        data["session"]["board"] = board
        for source in data["sources"]:
            source["session"]["board"] = board
        results.append(_save_case(output, f"17-board-{index}", data, ["budget"]))

    pilot = ROOT.parents[1] / "tmp" / "kp-public-pilot-2026-10-19"
    saved = [
        pilot / name for name in ("resume.md", "meeting.html", "official-agenda-and-exhibits.pdf")
    ]
    if all(path.is_file() for path in saved):
        packet_hash = hashlib.sha256(saved[2].read_bytes()).hexdigest()
        if packet_hash != "f0bfcf97237bd01c51ea62e1cc04290bb401fd50e87298d80ddcc8bad8f1cfee":
            raise ValueError("saved pilot packet has changed; review before comparison")
        resume = saved[0].read_text(encoding="utf-8")
        if "$7,254,629" not in resume or "$27,677,505" not in resume:
            raise ValueError("saved reviewed pilot facts missing")
        data = fixture()
        data["sources"][1].update(
            url="https://www.kingphilip.org/wp-content/uploads/2026/10/"
            "School-Committee-Meeting-101926.pdf",
            byte_hash=packet_hash,
            local_path=str(saved[2]),
        )
        # Unknown recording bytes stay unknown; never hash the review as recording bytes.
        data["sources"][0]["kind"] = "packet"
        data["sources"][0]["key"] = "packet"
        data["sources"][0]["url"] = data["sources"][1]["url"]
        data["sources"][0]["local_path"] = str(saved[2])
        data["sources"][0]["byte_hash"] = packet_hash
        data["sources"].append(
            {
                **data["sources"][0],
                "key": "recording",
                "kind": "recording",
                "url": "https://videoplayer.telvue.com/player/"
                "LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui/media/1052669",
                "byte_hash": None,
                "local_path": "",
            }
        )
        data["claims"] = [
            claim(
                "budget",
                "The FY27 Q1 report showed $7,254,629 in YTD "
                "spending and $27,677,505 in encumbrances.",
                source="packet",
            )
        ]
        data["claims"][0]["citations"][0]["locator"] = "PDF p. 40, Total All Accounts row"
        data["claims"][0]["caveats"] = [
            "Saved November 15 reviewed pilot comparison; Stage 1 adds no factual verification."
        ]
        data["checks"]["claims"] = [
            check(
                "budget",
                excerpt="$7,254,629; $27,677,505",
                context="Saved resume.md budget-position paragraph.",
            )
        ]
        data["coverage"].update(
            processed_intervals=[],
            media_identity=None,
            gaps=[
                "Only the saved budget presentation comparison is included; "
                "other business and outcomes are unprocessed."
            ],
        )
        results.append(_save_case(output, "18-saved-kp-pilot-comparison", data, ["budget"]))
        (output / "saved-pilot-hashes.json").write_text(
            json.dumps(
                {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in saved},
                indent=2,
            ),
            encoding="utf-8",
        )
    else:
        results.append({"case": "18-saved-kp-pilot-comparison", "status": "missing saved sources"})

    report = {
        "notice": "Synthetic decision rehearsal only; no board qualifies for production.",
        "cases": results,
        "boards_qualified": [],
        "new_source_verification": False,
        "delivery": False,
        "live_database_access": False,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    rows = []
    for result in results:
        link = (
            f'<a href="{html.escape(result["event"])}/preview.html">Preview</a>'
            if "event" in result
            else "Unavailable"
        )
        rows.append(f"<li>{html.escape(result['case'])}: {link}</li>")
    (output / "index.html").write_text(
        "<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Private Stage 1 rehearsal</title><body style='font:18px/1.7 system-ui;"
        "max-width:60rem;margin:2rem auto;padding:1rem'><h1>Private Stage 1 rehearsal</h1>"
        "<p>Synthetic checks only. No publication, email delivery or board qualification.</p>"
        "<ul>" + "".join(rows) + "</ul></body></html>",
        encoding="utf-8",
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = rehearse(args.output)
    print(
        json.dumps(
            {"output": str(args.output), "cases": len(result["cases"]), "boards_qualified": []}
        )
    )
