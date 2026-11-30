import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from api.automatic_summary import PREVIEW_ROOT, load_snapshot
from pipeline.kp_daily import OCTOBER_PACKET_VERSIONS, DailyRun, due_date
from pipeline.terra_runner import atomic_json, single_writer
from tests.phase3_fixture import DailyFixture


class DailyTests(unittest.TestCase):
    def test_october_packet_exception_through_daily_entry_point(self):
        from tests.rehearse_phase1 import write_pdf

        f = self.f
        probe = f.source.parent / "probe.pdf"
        write_pdf("fixture", probe)
        digest = hashlib.sha256(probe.read_bytes()).hexdigest()
        versions = dict.fromkeys(OCTOBER_PACKET_VERSIONS, digest)
        for url in versions:
            f.document("2026-10-19")
            f.docs[-1].update(source_url=url, doc_type="Meeting Packet")
        with patch("pipeline.kp_daily.OCTOBER_PACKET_VERSIONS", versions):
            # Newly discovered archive rows become eligible after the first baseline.
            docs, f.docs = f.docs, []
            f.run()
            f.docs = docs
            result = f.run(1)
            self.assertFalse(result["held"])
            snapshot = self.snapshot(result)
            self.assertEqual(len(snapshot.document_sources), 1)
            self.assertFalse(snapshot.document_sources[0].url.endswith("-pub-2.pdf"))
            self.assertFalse(f.run(2)["jobs"])
            versions[next(iter(versions))] = "changed"
            self.assertTrue(f.run(3)["held"])
            versions[next(iter(versions))] = digest
            f.document("2026-10-19", suffix="third")
            f.docs[-1]["doc_type"] = "Meeting Packet"
            self.assertTrue(f.run(4)["held"])

    def test_changed_hold_reason_sends_once_after_previous_delivery(self):
        f = self.f
        state = {"start_date": "2026-11-28", "notices": {}, "failures": {}, "dependencies": {}}
        run = DailyRun(f.output, state, f.now, f.start, {"pilot_ids": []})
        f.output.mkdir()
        run.hold("meeting:2026-10-19", "Date conflict")
        run.finish(f.send)
        run.hold("meeting:2026-10-19", "Multiple packet links")
        self.assertEqual(state["notices"]["hold:meeting:2026-10-19"]["status"], "pending")
        run.finish(f.send)
        run.hold("meeting:2026-10-19", "Multiple packet links")
        run.finish(f.send)
        self.assertEqual(len(f.mail), 2)
        self.assertIn("Multiple packet links", f.mail[1][0])

    def setUp(self):
        PREVIEW_ROOT.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=PREVIEW_ROOT)
        self.addCleanup(temp.cleanup)
        self.f = DailyFixture(Path(temp.name))

    def snapshot(self, report):
        return load_snapshot(self.f.output, report["jobs"][0]["meeting_id"])

    def test_agenda_then_late_recording_keeps_url_history_and_inputs(self):
        f = self.f
        f.document("2026-11-29")
        first = self.snapshot(f.run())
        f.videos.append(f.video("2026-11-29"))
        second = self.snapshot(f.run(2))
        self.assertEqual(first.meeting_id, second.meeting_id)
        self.assertEqual(first.document_sources, second.document_sources)
        self.assertIsNotNone(second.recording_source)
        self.assertTrue(list((f.output / "runs").glob("*/previous-snapshot.json")))
        for source in second.document_sources:
            self.assertTrue((f.output / source.saved_path).exists())
        self.assertEqual(f.run(2)["status"], "already_complete")
        self.assertEqual(len(f.calls), 2)

    def test_recording_then_document_reuses_full_transcript(self):
        f = self.f
        f.videos.append(f.video("2026-11-28"))
        first = self.snapshot(f.run())
        f.document("2026-11-28")
        second = self.snapshot(f.run(1))
        self.assertEqual(first.meeting_id, second.meeting_id)
        self.assertEqual(first.recording_source, second.recording_source)
        self.assertEqual(len(second.completed_document_ids), 1)
        self.assertIn("Fixture discussion.", f.calls[-1]["prompt"])
        self.assertFalse(any("unavailable" in gap for gap in second.coverage_gaps))

    def test_fallback_cleanup_keeps_transcripts_and_unresolved_media(self):
        f = self.f
        f.fallback = True
        f.videos.append(f.video("2026-11-28"))
        snapshot = self.snapshot(f.run())
        transcript = f.output / snapshot.recording_source.transcript_path
        audio = transcript.parent / "media" / "chunk-000.flac"
        self.assertTrue(audio.exists())
        f.run(29)
        self.assertTrue(audio.exists())
        report = f.run(31)
        self.assertFalse(audio.exists())
        self.assertTrue(transcript.exists())
        self.assertEqual(len(report["media_removed"]), 2)

    def test_reserve_and_unknown_allowance_defer_without_attempts(self):
        f = self.f
        f.document("2026-11-29")
        for offset, used in enumerate(([75, 36], None, [52, 36])):
            f.used = used
            report = f.run(offset)
            self.assertFalse(report["failures"])
            if offset < 2:
                self.assertTrue(report["deferred"])
        self.assertEqual(len(f.calls), 1)

    def test_retry_next_day_then_stop_and_deliver_one_consolidated_notice(self):
        f = self.f
        f.document("2026-11-29")
        f.fail_generation = True
        f.fail_mail = True
        first = f.run()
        self.assertEqual(next(iter(first["failures"].values()))["attempts"], 1)
        self.assertEqual(f.run()["status"], "already_complete")
        second = f.run(1)
        self.assertEqual(next(iter(second["failures"].values()))["attempts"], 2)
        self.assertEqual(second["pending_alerts"], 1)
        f.fail_mail = False
        self.assertEqual(f.run(2)["pending_alerts"], 0)
        f.run(3)
        self.assertEqual(len(f.calls), 2)
        self.assertEqual(len(f.mail), 1)

    def test_first_failure_recovers_next_day(self):
        f = self.f
        f.document("2026-11-29")
        f.fail_generation = True
        f.run()
        f.fail_generation = False
        self.assertFalse(f.run(1)["failures"])
        self.assertEqual(len(f.calls), 2)
        self.assertFalse(f.mail)

    def test_baselines_exclude_archive_but_allow_newly_listed_old_meeting(self):
        f = self.f
        f.document("2026-01-01")
        self.assertFalse(f.run()["jobs"])
        f.document("2026-02-01")
        f.videos.append(f.video("2026-03-01", "300"))
        report = f.run(1)
        self.assertEqual(
            [row["meeting_date"] for row in report["jobs"]], ["2026-03-01", "2026-02-01"]
        )

    def test_failed_listing_does_not_initialize_baseline(self):
        f = self.f
        f.fail_discovery = True
        f.videos = []
        f.run()
        self.assertIsNone(f.state()["document_baseline"])
        self.assertIsNone(f.state()["recording_baseline"])
        f.fail_discovery = False
        f.videos = [f.video("2026-01-01")]
        f.run(1)
        self.assertIsNotNone(f.state()["document_baseline"])
        self.assertIsNotNone(f.state()["recording_baseline"])

    def test_discovery_conflict_without_document_is_actionable(self):
        from pipeline.source_checks import SourceCheckResult

        f = self.f
        issue = "Title and filename conflict: https://www.kingphilip.org/conflict.pdf"
        result = SourceCheckResult(
            "fixture",
            "fixture",
            "fixture",
            "King Philip School Committee",
            documents_found=1,
            association_issues={"2026-11-29": [issue]},
        )
        f.importer = lambda **kwargs: [result]
        report = f.run()
        self.assertIn(issue, report["held"]["meeting:2026-11-29"])
        self.assertEqual(len(f.mail), 1)
        f.run(1)
        self.assertEqual(len(f.mail), 1)
        self.assertFalse(f.calls)

    def test_archive_conflicts_are_baselined_but_new_older_conflicts_alert(self):
        from pipeline.source_checks import SourceCheckResult

        f = self.f
        issues = {"2025-08-25": ["Wrong filename: https://www.kingphilip.org/old.pdf"]}
        f.importer = lambda **kwargs: [
            SourceCheckResult(
                "fixture",
                "fixture",
                "fixture",
                "King Philip School Committee",
                documents_found=1,
                association_issues=issues,
            )
        ]
        self.assertFalse(f.run()["held"])
        issues["2025-04-25"] = issues["2025-08-25"]
        self.assertFalse(f.run(1)["held"])
        issues["2025-09-01"] = ["New conflict: https://www.kingphilip.org/new.pdf"]
        report = f.run(2)
        self.assertEqual(list(report["held"]), ["meeting:2025-09-01"])
        self.assertEqual(len(f.mail), 1)

    def test_old_selected_pilot_conflicts_still_alert(self):
        from pipeline.source_checks import SourceCheckResult

        f = self.f
        f.document("2026-10-19")
        f.run()
        # The preview retains selected pilot IDs independently of the daily start date.
        pilot = f.output / "pilot.json"
        settings = json.loads(pilot.read_text())
        settings["pilot_ids"] = [1]
        atomic_json(pilot, settings)
        f.importer = lambda **kwargs: [
            SourceCheckResult(
                "fixture",
                "fixture",
                "fixture",
                "King Philip School Committee",
                documents_found=1,
                association_issues={"2026-10-19": ["Pilot conflict URL"]},
            )
        ]
        self.assertTrue(f.run(2)["held"])

    def test_ambiguity_and_subcommittee_leave_existing_page_unchanged(self):
        f = self.f
        f.document("2026-11-29")
        prior = self.snapshot(f.run())
        f.document("2026-11-29", "other-agenda")
        f.document("2026-11-29", "policy", "Policy Subcommittee Agenda")
        report = f.run(1)
        self.assertTrue(report["held"])
        self.assertEqual(load_snapshot(f.output, prior.meeting_id), prior)
        self.assertEqual(len(f.calls), 1)

    def test_source_order_upcoming_then_recording_then_older_documents(self):
        f = self.f
        for day in ["2026-11-30", "2026-11-29", "2026-11-28"]:
            f.document(day)
        f.videos.append(f.video("2026-11-28"))
        report = f.run(1)
        self.assertEqual(
            [job["meeting_date"] for job in report["jobs"]],
            ["2026-11-29", "2026-11-30", "2026-11-28", "2026-11-28"],
        )

    def test_interrupted_after_publication_resumes_without_generating_again(self):
        f = self.f
        f.document("2026-11-29")
        from pipeline.kp_daily import DailyRun

        with patch.object(DailyRun, "finish", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                f.run()
        self.assertEqual(f.run()["sources_skipped"], 1)
        self.assertEqual(len(f.calls), 1)

    def test_process_lock_overlap_termination_and_reacquisition(self):
        f = self.f
        f.output.mkdir()
        code = (
            "from pathlib import Path; import time; "
            "from pipeline.terra_runner import single_writer; "
            f"p=Path({str(f.output)!r}); "
            'ctx=single_writer(p); ctx.__enter__(); print("locked",flush=True); time.sleep(30)'
        )
        child = subprocess.Popen(
            [sys.executable, "-B", "-c", code],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            self.assertEqual(child.stdout.readline().strip(), "locked")
            with self.assertRaises(FileExistsError):
                f.run()
        finally:
            child.terminate()
            child.communicate(timeout=10)
        with single_writer(f.output):
            pass

    def test_due_day_eastern_boundary(self):
        self.assertEqual(str(due_date(datetime(2026, 11, 28, 12, 59, tzinfo=UTC))), "2026-11-27")
        self.assertEqual(str(due_date(datetime(2026, 11, 28, 13, tzinfo=UTC))), "2026-11-28")

    def test_failed_update_preserves_page_and_retry_adds_recording(self):
        f = self.f
        f.document("2026-11-29")
        prior = self.snapshot(f.run())
        f.videos.append(f.video("2026-11-29"))
        f.fail_generation = True
        self.assertTrue(f.run(2)["failures"])
        self.assertEqual(load_snapshot(f.output, prior.meeting_id), prior)
        f.fail_generation = False
        self.assertFalse(f.run(3)["failures"])
        self.assertIsNotNone(load_snapshot(f.output, prior.meeting_id).recording_source)

    def test_unresolved_media_retained_after_thirty_days(self):
        f = self.f
        f.fallback = True
        f.fail_generation = True
        f.videos.append(f.video("2026-11-28"))
        f.run()
        audio = list((f.output / "runs").glob("*/media/chunk-000.flac"))
        self.assertEqual(len(audio), 1)
        f.run(31)
        self.assertTrue(audio[0].exists())

    def test_adopts_existing_preview_with_older_start_and_selected_pilot(self):
        f = self.f
        from datetime import date

        from pipeline.db import get_db, insert_document
        from pipeline.local_document_run import _open_pilot

        with closing(get_db(str(f.source))) as db:
            insert_document(
                db,
                dict(
                    body_slug="King Philip School Committee",
                    meeting_date="2026-10-19",
                    doc_type="Agenda",
                    title="Pilot agenda",
                    document_format="text_pdf",
                    source_url="https://www.kingphilip.org/pilot.pdf",
                ),
            )
        f.output.mkdir()
        _open_pilot(f.source, f.output, date(2026, 10, 19), [1], date(2026, 11, 28))
        report = f.run()
        self.assertEqual(report["jobs"][0]["meeting_date"], "2026-10-19")

    def test_same_day_recording_collision_holds_without_work(self):
        f = self.f
        f.videos += [f.video("2026-11-28", "201"), f.video("2026-11-28", "202")]
        report = f.run()
        self.assertTrue(report["held"])
        self.assertFalse(f.calls)

    def test_second_meeting_rehearsal(self):
        from tests.rehearse_phase3 import rehearse

        evidence = rehearse(self.f.source.parent / "rehearsal")
        self.assertEqual(evidence["model_calls"], 4)
        self.assertEqual(evidence["meeting_urls"], ["/meetings/1", "/meetings/2"])

    def test_legacy_transcript_without_audio_seconds_is_reused(self):
        f = self.f
        f.fallback = True
        f.videos.append(f.video("2026-11-28"))
        prior = self.snapshot(f.run())
        path = f.output / prior.recording_source.transcript_path
        transcript = json.loads(path.read_text(encoding="utf-8"))
        transcript.pop("audio_seconds")
        atomic_json(path, transcript)
        f.document("2026-11-28")
        report = f.run(1)
        self.assertFalse(report["failures"])
        self.assertEqual(self.snapshot(report).recording_source, prior.recording_source)

    def test_persistent_unknown_allowance_notifies_once_and_reserve_is_not_failure(self):
        f = self.f
        f.document("2026-11-29")
        f.used = None
        self.assertFalse(f.run()["failures"])
        self.assertFalse(f.mail)
        f.run(1)
        f.run(2)
        self.assertEqual(len(f.mail), 1)
        self.assertEqual(f.calls, [])
        f.used = [75, 36]
        self.assertFalse(f.run(3)["failures"])
        self.assertNotIn("allowance", f.state()["dependencies"])

    def test_atomic_state_retries_transient_denial_and_preserves_prior_on_failure(self):
        path = self.f.source.parent / "state.json"
        atomic_json(path, {"previous": True})
        replace = os.replace
        with patch(
            "pipeline.terra_runner.os.replace", side_effect=[PermissionError(), None]
        ) as move:
            # Perform the actual rename on the successful attempt.
            def retry(source, target):
                if move.call_count == 1:
                    raise PermissionError()
                return replace(source, target)

            move.side_effect = retry
            atomic_json(path, {"new": True})
            self.assertEqual(move.call_count, 2)
        before = path.read_bytes()
        with (
            patch("pipeline.terra_runner.os.replace", side_effect=PermissionError()),
            patch("pipeline.terra_runner.time.sleep"),
        ):
            with self.assertRaises(PermissionError):
                atomic_json(path, {"lost": True})
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(list(path.parent.glob("*.pending")))
