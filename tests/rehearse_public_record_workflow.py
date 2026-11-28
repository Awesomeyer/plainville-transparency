"""Generate a synthetic local CLI rehearsal and HTML evidence. No real approvals."""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from api.config import settings
from api.main import app
from api.public_record_contract import PublicRecordContract
from pipeline.public_record_migrations import (
    apply_migrations,
    create_disposable_copy,
    inspect_rehearsal,
)
from tests import test_public_record_phase2 as fixtures
from tests.public_record_test_support import action_request


def run(output):
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    factory = fixtures.PublicRecordMigrationTests()
    factory.setUp()
    database = output / "SIMULATED-publication-disposable.db"
    try:
        create_disposable_copy(factory.source_path, database)
        apply_migrations(database)
        data = factory._record(include_recording=True).model_dump(mode="json")
        data.update(publication_state="draft", headline="SyntheticCobaltClaim")
        data["provenance"]["prepared_by"] = "SIMULATED preparer - rehearsal only"
        (output / "draft.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    finally:
        factory.tearDown()

    proof = {
        "notice": "All reviewer/publisher actions below are simulated synthetic fixtures.",
        "states": {},
    }

    def cli(*args):
        completed = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "pipeline.public_record_workflow",
                "--db",
                str(database),
                *map(str, args),
            ],
            check=True,
            text=True,
            encoding="utf-8",
            capture_output=True,
            env={**__import__("os").environ, "PYTHONUTF8": "1"},
        )
        return json.loads(completed.stdout)

    events = []

    def action(name, **changes):
        request = action_request(database, name, **changes)
        file = output / f"{len(events):02d}-{name}-request.json"
        file.write_text(request.model_dump_json(indent=2), encoding="utf-8")
        event = cli("action", file)
        events.append(event)
        return event

    def capture(name):
        before = database.read_bytes()
        with mock.patch.multiple(
            settings,
            db_path=str(database),
            environment="production",
            local_public_record_demo=False,
        ):
            client = TestClient(app)
            response = client.get("/meetings/177")
            proof["states"][name] = {"status": response.headers["X-Public-Record-Status"]}
            for suffix, route in (
                ("", "/meetings/177"),
                ("-search", "/search?q=SyntheticCobaltClaim"),
                ("-official", "/search?q=Regular%20Meeting"),
                ("-home", "/"),
                ("-body", "/bodies/Plainville%20School%20Committee"),
            ):
                html = client.get(route).text.replace("http://testserver/static/", "/static/")
                (output / f"{name}{suffix}.html").write_text(html, encoding="utf-8")
        assert before == database.read_bytes(), "public reads changed fixture bytes"

    events.append(
        cli(
            "prepare",
            output / "draft.json",
            "--request-id",
            "synthetic-prepare",
            "--reason",
            "Synthetic local rehearsal",
        )
    )
    capture("draft")
    action("validate")
    (output / "review-packet.json").write_text(
        json.dumps(cli("packet", "177"), indent=2), encoding="utf-8"
    )
    capture("validated")
    action("approve", review_notes="PrivateVioletReviewNote")
    capture("approved")
    action("publish")
    capture("published")
    data = cli("packet", "177")["candidate"]
    data["headline"] = "SyntheticAmberReplacement"
    action("correct", revision=PublicRecordContract.model_validate(data))
    capture("correction-draft")
    action("validate")
    action("approve")
    action("publish", public_note="Reviewed synthetic correction.", public_note_approved=True)
    capture("replacement")
    action(
        "withdraw",
        reason="PrivateScarletConcern",
        public_note="Withdrawn pending source review.",
        public_note_approved=True,
    )
    capture("withdrawn")
    action("revise")
    capture("post-withdrawal-draft")
    action("validate")
    action("approve")
    action("restore", public_note="Restored after simulated review.", public_note_approved=True)
    capture("restored")
    inspection = inspect_rehearsal(database)
    assert inspection["private_unchanged"]
    proof["private_unchanged"] = True
    proof["public_reads_unchanged_bytes"] = True
    proof["actions"] = len(events)
    (output / "events.json").write_text(json.dumps(events, indent=2), encoding="utf-8")
    (output / "proof.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")
    (output / "static").mkdir()
    shutil.copyfile(Path("api/static/site.css"), output / "static/site.css")
    print(json.dumps(proof, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new local evidence directory")
    run(parser.parse_args().output)
