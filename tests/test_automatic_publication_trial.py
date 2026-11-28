"""Boundary and adversarial tests; every verifier result is explicitly synthetic."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from pipeline.automatic_publication_trial import (
    ROOT,
    Request,
    decide,
    digest,
    email_preview,
    history,
    render,
    run,
)
from tests.trial_test_support import check, claim, fixture, incident, request


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture()

    def state(self, prior=None):
        return decide(request(self.data), prior)

    def clear(self):
        self.data["claims"] = [claim("budget")]
        self.data["checks"]["claims"] = [check("budget")]

    def test_independent_claim_and_transitive_summary_filter(self):
        self.data["claims"].append(claim("headline", kind="headline", dependencies=["overview"]))
        self.data["checks"]["claims"].append(check("headline"))
        state = self.state()
        self.assertEqual(state["included"], ["budget"])
        self.assertEqual(set(state["withheld"]), {"unclear", "overview", "headline"})
        self.assertEqual(state["decision"], "would_publish_partial")
        self.assertEqual(state["notifications"], [])

    def test_complete_and_partial_coverage(self):
        self.clear()
        self.data["coverage"].update(complete=True, gaps=[], processed_intervals=[[0, 7200]])
        self.assertEqual(self.state()["decision"], "would_publish")
        self.data["coverage"]["processed_intervals"] = [[1, 7200]]
        with self.assertRaises(ValidationError):
            request(self.data)

    def test_no_qualifying_claims_metadata_only(self):
        self.data["checks"]["claims"][0]["result"] = "unsupported"
        state = self.state()
        self.assertEqual(state["decision"], "would_withhold")
        self.assertIn("Coverage pending", render(state))
        self.assertNotIn("WITHHELD_SECRET", render(state))

    def test_agenda_cannot_establish_outcome(self):
        self.clear()
        self.data["claims"] = [claim("budget", kind="agenda", source="agenda")]
        self.assertEqual(self.state()["included"], ["budget"])
        self.assertIn("Agenda notes", render(self.state()))
        self.data["claims"][0]["kind"] = "outcome"
        self.assertEqual(self.state()["included"], [])

    def test_outcome_details_must_be_checked(self):
        self.clear()
        self.data["claims"][0]["kind"] = "outcome"
        self.assertEqual(self.state()["included"], ["budget"])
        self.data["checks"]["claims"][0]["outcome_check"] = False
        self.assertEqual(self.state()["included"], [])

    def test_unread_visual_cannot_be_verified_by_transcript(self):
        self.clear()
        self.data["checks"]["claims"][0].update(requires_visual=True, visual_check=False)
        self.assertEqual(self.state()["included"], [])

    def test_calculation_requires_checked_inputs(self):
        self.clear()
        self.data["claims"].append(claim("total", kind="calculation", dependencies=["budget"]))
        self.data["checks"]["claims"].append(check("total"))
        self.assertEqual(self.state()["included"], ["budget", "total"])
        self.data["checks"]["claims"][0]["result"] = "unresolved"
        self.assertEqual(self.state()["included"], [])

    def test_summary_cannot_omit_dependency_declaration(self):
        self.clear()
        self.data["claims"][0]["kind"] = "headline"
        self.assertEqual(self.state()["included"], [])

    def test_wrong_date_body_session_ambiguity_and_url(self):
        for field, value in (
            ("date", "2026-10-20"),
            ("board", "Other"),
            ("session_id", "competing-session"),
        ):
            with self.subTest(field=field):
                data = fixture()
                data["sources"][0]["session"][field] = value
                self.assertEqual(decide(request(data))["included"], [])
        for value in (
            "javascript:alert(1)",
            "https://evil.example/source",
            "https://www.kingphilip.org@evil.example/",
            "https://www.kingphilip.org:9/",
        ):
            with self.subTest(url=value):
                self.data = fixture()
                self.data["sources"][0]["url"] = value
                self.assertEqual(self.state()["included"], [])
        self.data = fixture()
        self.data["sources"][0]["identity_check"] = "ambiguous"
        self.assertEqual(self.state()["included"], [])

    def test_empty_uninspected_and_self_asserted_checks(self):
        for field in ("inspected", "support_check", "rendering_check", "integrity_check"):
            self.data = fixture()
            self.data["checks"]["claims"][0][field] = False
            self.assertEqual(self.state()["included"], [])
        self.data["checks"]["claims"] = []
        self.assertEqual(self.state()["included"], [])
        self.data["checks"]["mode"] = "generator-assertion"
        with self.assertRaises(ValidationError):
            request(self.data)

    def test_missing_and_cyclic_dependencies(self):
        self.clear()
        self.data["claims"][0]["dependencies"] = ["missing"]
        self.assertEqual(self.state()["included"], [])
        self.data["claims"] = [
            claim("a", dependencies=["b"]),
            claim("b", dependencies=["a"]),
            claim("independent"),
        ]
        self.data["checks"]["claims"] = [check("a"), check("b"), check("independent")]
        self.assertEqual(self.state()["included"], ["independent"])

    def test_malformed_unknown_duplicate_and_forged_human_fields(self):
        for mutate in (
            lambda d: d.update(human_approved=True),
            lambda d: d["checks"].update(human_approval="Greg"),
            lambda d: d["claims"].append(deepcopy(d["claims"][0])),
            lambda d: d["checks"]["claims"].append(check("absent")),
            lambda d: d["sources"].append(deepcopy(d["sources"][0])),
            lambda d: d["coverage"].pop("gaps"),
            lambda d: d.update(format_version=True),
        ):
            with self.subTest(mutate=mutate):
                data = fixture()
                mutate(data)
                with self.assertRaises(ValidationError):
                    request(data)

    def test_stale_check_binding_rejected_for_all_inputs(self):
        good = request(self.data).model_dump()
        for mutate in (
            lambda d: d["claims"][0].update(text="changed"),
            lambda d: d["sources"][0].update(byte_hash=digest("changed")),
            lambda d: d["checks"].update(checker_version="changed"),
            lambda d: d.update(policy_version="changed"),
            lambda d: d["coverage"].update(gaps=["changed"]),
            lambda d: d.update(incidents=[incident()]),
        ):
            data = deepcopy(good)
            mutate(data)
            with self.assertRaises(ValidationError):
                Request.model_validate(data)

    def test_rejected_update_preserves_prior_but_source_and_policy_drift_do_not(self):
        prior = self.state()
        self.data["checks"]["claims"] = []
        state = self.state(prior)
        self.assertTrue(state["retained_prior"])
        self.assertEqual(state["included"], ["budget"])
        for field in ("policy_version", "checker_version", "byte_hash"):
            data = deepcopy(self.data)
            if field == "checker_version":
                data["checks"][field] = "changed"
            elif field == "byte_hash":
                data["sources"][0][field] = digest("changed")
            else:
                data[field] = "changed"
            self.assertEqual(decide(request(data), prior)["included"], [])

    def test_material_error_suppresses_and_never_auto_restores_even_renamed_claims(self):
        prior = self.state()
        self.data["incidents"] = [incident()]
        state = self.state(prior)
        self.assertEqual(state["decision"], "would_suppress")
        self.assertEqual(state["included"], [])
        self.assertEqual(len(state["notifications"]), 1)
        self.data["incidents"] = []
        self.data["claims"] = [claim("renamed")]
        self.data["checks"]["claims"] = [check("renamed")]
        self.assertEqual(self.state(state)["included"], [])
        self.data["incidents"] = [incident(affected_claim_ids=[], status="resolved")]
        resolved = self.state(state)
        self.assertEqual(resolved["included"], [])

    def test_safe_isolation_keeps_independent_agenda(self):
        self.data["claims"].append(claim("agenda", source="agenda", kind="agenda"))
        self.data["checks"]["claims"].append(check("agenda"))
        prior = self.state()
        self.data["incidents"] = [incident()]
        state = self.state(prior)
        self.assertEqual(state["included"], ["agenda"])

    def test_corrected_wrong_meeting_identity_can_suppress_prior_publication(self):
        prior = self.state()
        self.data["sources"][0]["identity_check"] = "wrong"
        self.data["sources"][0]["session"]["date"] = "2026-10-20"
        self.data["incidents"] = [incident(category="wrong_meeting")]
        state = self.state(prior)
        self.assertEqual(state["decision"], "would_suppress")
        self.assertEqual(state["included"], [])
        self.assertEqual(len(state["notifications"]), 1)

    def test_incident_dedupe_material_change_and_resolution(self):
        self.data["incidents"] = [incident()]
        state = self.state()
        self.data["observed_at"] = "2026-11-17T01:00:00Z"
        self.data["incidents"][0]["evidence_locator"] = "different wording only"
        repeated = self.state(state)
        self.assertEqual(repeated["notifications"], [])
        self.data["incidents"][0]["action"] = "Different required action."
        changed = self.state(repeated)
        self.assertEqual(len(changed["notifications"]), 1)
        self.assertEqual(set(changed["incidents"]), set(state["incidents"]))
        self.data["incidents"][0]["status"] = "resolved"
        resolved = self.state(changed)
        self.assertEqual(len(resolved["notifications"]), 1)
        self.assertEqual(self.state(resolved)["notifications"], [])

    def test_failure_trigger_fake_clock_and_success_reset(self):
        self.data["incidents"] = [
            incident(category="source_failure", observation="failure", affected_claim_ids=[])
        ]
        state = None
        for time, count in (
            ("2026-11-17T00:00:00Z", 0),
            ("2026-11-17T01:00:00Z", 0),
            ("2026-11-18T00:00:00Z", 1),
            ("2026-11-19T00:00:00Z", 0),
        ):
            self.data["observed_at"] = time
            state = self.state(state)
            self.assertEqual(len(state["notifications"]), count)
        self.data["incidents"][0]["observation"] = "success"
        state = self.state(state)
        self.assertEqual(next(iter(state["incidents"].values()))["failures"], [])

    def test_same_instant_cannot_count_as_two_source_failures(self):
        self.data["incidents"] = [
            incident(category="source_failure", observation="failure", affected_claim_ids=[])
        ]
        state = self.state()
        self.data["observed_at"] = "2026-11-16T19:00:00-05:00"
        state = self.state(state)
        self.data["observed_at"] = "2026-11-18T00:00:00Z"
        state = self.state(state)
        self.assertEqual(state["notifications"], [])
        self.assertEqual(len(next(iter(state["incidents"].values()))["failures"]), 2)

    def test_search_detail_and_email_hide_withheld_claims_and_escape_html(self):
        self.data["claims"][0]["text"] = "<script>alert('x')</script> & useful"
        state = self.state()
        for query in (None, "", "WITHHELD_SECRET"):
            output = render(state, query)
            self.assertNotIn("WITHHELD_SECRET", output)
            self.assertNotIn("WITHHELD_OVERVIEW", output)
            self.assertNotIn("<script>", output)
        self.assertIn("&lt;script&gt;", render(state))
        self.data["incidents"] = [incident()]
        state = self.state(state)
        mail = email_preview(state, state["notifications"][0])
        self.assertNotIn("WITHHELD_SECRET", mail)
        self.assertNotIn("To:", mail)
        self.assertIn("Needed from you", mail)
        self.assertNotIn("useful", render(state, "useful"))

    def test_session_change_and_backwards_clock_rejected(self):
        prior = self.state()
        self.data["observed_at"] = "2026-11-16T00:00:00Z"
        with self.assertRaises(ValueError):
            self.state(prior)
        self.data = fixture()
        self.data["session"]["session_id"] = "another"
        with self.assertRaises(ValueError):
            self.state(prior)


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="test-", dir=ROOT)
        self.directory = Path(self.temp.name) / "run"
        self.request = request(fixture())

    def tearDown(self):
        self.temp.cleanup()

    def test_atomic_artifacts_retry_and_reused_identity(self):
        path, state = run(self.request, self.directory)
        self.assertEqual(run(self.request, self.directory), (path, state))
        self.assertEqual(len(history(self.directory)[0]), 1)
        self.assertTrue((path / "search.html").exists())
        changed = self.request.model_dump()
        changed["claims"][0]["text"] = "changed"
        with self.assertRaises(ValueError):
            run(request(changed), self.directory)

    def test_corrupt_any_saved_output_fails_closed(self):
        path, _ = run(self.request, self.directory)
        for filename in ("decision.json", "preview.html", "state.json", "seal.json"):
            file = path / filename
            original = file.read_text(encoding="utf-8")
            file.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                history(self.directory)
            file.write_text(original, encoding="utf-8")

    def test_interrupted_write_has_no_eligible_event_and_retry_succeeds(self):
        # Initialize the empty head before injecting a mid-event write interruption.
        from pipeline.automatic_publication_trial import _write_head

        self.directory.mkdir()
        _write_head(self.directory, 0, None)
        with patch("pipeline.automatic_publication_trial.os.fsync", side_effect=OSError("stop")):
            with self.assertRaises(OSError):
                run(self.request, self.directory)
        self.assertEqual(history(self.directory)[0], [])
        stage = self.directory / ".staging-interrupted"
        stage.mkdir()
        (stage / "state.json").write_text("bad", encoding="utf-8")
        run(self.request, self.directory)
        self.assertEqual(len(history(self.directory)[0]), 1)

    def test_chained_events_and_corrupt_prior_not_fallback(self):
        path, _ = run(self.request, self.directory)
        data = fixture()
        data["action_id"] = "second"
        data["checks"]["claims"] = []
        _, state = run(request(data), self.directory)
        self.assertEqual(state["included"], ["budget"])
        self.assertEqual(len(history(self.directory)[0]), 2)
        (path / "checks.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            run(request(data), self.directory)

    def test_transient_windows_rename_denial_and_persistent_denial(self):
        rename = Path.rename
        calls = []

        def denied_once(path, target):
            calls.append(path)
            if len(calls) == 1:
                raise PermissionError("transient scanner handle")
            return rename(path, target)

        with (
            patch.object(Path, "rename", denied_once),
            patch("pipeline.automatic_publication_trial.time.sleep"),
        ):
            run(self.request, self.directory)
        self.assertEqual(len(history(self.directory)[0]), 1)
        data = fixture()
        data["action_id"] = "next"
        with (
            patch.object(Path, "rename", side_effect=PermissionError("persistent")),
            patch("pipeline.automatic_publication_trial.time.sleep"),
        ):
            with self.assertRaises(PermissionError):
                run(request(data), self.directory)
        self.assertEqual(len(history(self.directory)[0]), 1)

    def test_no_writes_outside_trial_tree(self):
        for path in (ROOT, ROOT.parent / "outside", Path("plainville.db")):
            with self.assertRaises(ValueError):
                run(self.request, path)

    def test_tail_deletion_is_not_accepted_as_older_valid_publication(self):
        run(self.request, self.directory)
        data = fixture()
        data.update(action_id="suppress", incidents=[incident()])
        path, _ = run(request(data), self.directory)
        path.rename(Path(self.temp.name) / "removed-event")
        with self.assertRaises(ValueError):
            history(self.directory)
        with self.assertRaises(ValueError):
            run(self.request, self.directory)

    def test_interrupted_head_commit_can_recover_only_complete_verified_event(self):
        from pipeline.automatic_publication_trial import _write_head

        calls = []

        def interrupt_final_head(run_dir, count, seal):
            calls.append(count)
            if count == 1:
                raise OSError("crash after event rename")
            return _write_head(run_dir, count, seal)

        with patch("pipeline.automatic_publication_trial._write_head", interrupt_final_head):
            with self.assertRaises(OSError):
                run(self.request, self.directory)
        with self.assertRaises(ValueError):
            history(self.directory)
        path, _ = run(self.request, self.directory)
        self.assertEqual(path.name, "000001")
        self.assertEqual(len(history(self.directory)[0]), 1)

    def test_duplicate_json_keys_rejected(self):
        path, _ = run(self.request, self.directory)
        file = path / "seal.json"
        file.write_text('{"hash": "a", "hash": "b"}', encoding="utf-8")
        with self.assertRaises(ValueError):
            history(self.directory)

    def test_no_network_email_database_or_production_imports(self):
        # Actual execution under denied transports; no mocking of the decision engine.
        with (
            patch("socket.socket", side_effect=AssertionError("network forbidden")),
            patch("smtplib.SMTP", side_effect=AssertionError("email forbidden")),
            patch("sqlite3.connect", side_effect=AssertionError("database forbidden")),
        ):
            run(self.request, self.directory)
        text = Path("pipeline/automatic_publication_trial.py").read_text(encoding="utf-8")
        self.assertNotIn("from pipeline.digest", text)
        self.assertNotIn("from api.public_record_actions", text)


if __name__ == "__main__":
    unittest.main()
