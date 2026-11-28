"""End-to-end operator and public visibility tests; all humans are simulated."""

import json
import sqlite3
import unittest
from contextlib import closing
from unittest import mock

from fastapi.testclient import TestClient

from api.config import Settings, settings
from api.db import ReadOnlyDB
from api.main import app
from api.public_record_actions import ActionRequest, editorial
from api.public_record_contract import PublicRecordContract
from pipeline import public_record_migrations as migrations
from pipeline.public_record_workflow import perform_action, review_packet
from tests import test_public_record_phase2 as fixtures
from tests.public_record_test_support import act, action_request


class PublicRecordWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PublicRecordMigrationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.path = self.fixture.copy_path
        migrations.apply_migrations(self.path)
        data = self.fixture._record(include_recording=True).model_dump(mode="json")
        data["publication_state"] = "draft"
        data["headline"] = "SyntheticCobaltClaim"
        data["provenance"]["prepared_by"] = "SIMULATED preparer"
        self.draft = PublicRecordContract.model_validate(data)
        migrations.persist_public_record(self.path, self.draft)
        self.config = mock.patch.multiple(
            settings,
            db_path=str(self.path),
            environment="production",
            local_public_record_demo=False,
        )
        self.config.start()
        self.addCleanup(self.config.stop)
        self.client = TestClient(app)

    def action(self, name, **changes):
        # Mutators intentionally refuse the configured API database path.
        with mock.patch.object(settings, "db_path", "plainville.db"):
            return act(self.path, name, **changes)

    def request(self, name, **changes):
        with mock.patch.object(settings, "db_path", "plainville.db"):
            return action_request(self.path, name, **changes)

    def perform(self, request):
        with mock.patch.object(settings, "db_path", "plainville.db"):
            return perform_action(self.path, request)

    def packet(self):
        with mock.patch.object(settings, "db_path", "plainville.db"):
            return review_packet(self.path, 177)

    def publish(self):
        self.action("validate")
        self.action("approve")
        return self.action("publish")

    def rows(self, table):
        db = ReadOnlyDB(str(self.path))
        db.connect()
        try:
            return db.fetchall(f"SELECT * FROM {table} ORDER BY id")
        finally:
            db.close()

    def search(self, query):
        return self.client.get("/search", params={"q": query}).text

    def assert_hidden(self, claim="SyntheticCobaltClaim"):
        from bs4 import BeautifulSoup

        page = self.client.get("/meetings/177").text
        self.assertNotIn(claim, page)
        soup = BeautifulSoup(self.search(claim), "html.parser")
        self.assertFalse(soup.select('a[href="/meetings/177"]'))
        self.assertNotIn(claim, self.client.get("/").text)
        self.assertNotIn(claim, self.client.get("/bodies/Plainville%20School%20Committee").text)
        self.assertIn("/meetings/177", self.search("Regular Meeting"))

    def test_prepare_validate_approve_and_separate_publication(self):
        self.assert_hidden()
        with self.assertRaisesRegex(ValueError, "validated"):
            self.action("approve")
        self.action("validate")
        self.assert_hidden()
        with self.assertRaisesRegex(ValueError, "separate approval"):
            self.action("publish")
        self.action("approve", review_notes="PrivateVioletReviewNote")
        self.assert_hidden()
        approved = self.packet()
        event = self.action("publish")
        self.assertNotEqual(event.result_sha256, approved["candidate_sha256"])
        final = PublicRecordContract.model_validate(self.packet()["candidate"])
        self.assertEqual(
            editorial(final), editorial(PublicRecordContract.model_validate(approved["candidate"]))
        )
        page = self.client.get("/meetings/177")
        self.assertEqual(page.headers["X-Public-Record-Status"], "persistent-ready")
        self.assertIn("SyntheticCobaltClaim", page.text)
        self.assertIn("Human review recorded", page.text)
        self.assertIn("Mixed-based", page.text)
        self.assertNotIn("PrivateVioletReviewNote", page.text)
        self.assertIn("/meetings/177", self.search("SyntheticCobaltClaim"))
        self.assertNotIn("/meetings/177", self.search("PrivateVioletReviewNote"))

    def test_review_packet_is_complete_and_read_only(self):
        before = self.path.read_bytes()
        packet = self.packet()
        self.assertEqual(packet["candidate"], self.draft.model_dump(mode="json"))
        self.assertTrue(packet["previous_version_diff"])
        self.assertEqual(len(packet["reviewed_sources_template"]), 2)
        self.assertIn("narrative_and_claims", packet["checklist"])
        self.assertEqual(before, self.path.read_bytes())

    def test_forged_labels_and_raw_public_states_confer_no_authority(self):
        self.action("validate")
        data = self.packet()["candidate"]
        data["provenance"]["review_status"] = "approved"
        self.action("revise", revision=PublicRecordContract.model_validate(data))
        self.action("validate")
        with self.assertRaisesRegex(ValueError, "separate approval"):
            self.action("publish")
        data = self.packet()["candidate"]
        data["publication_state"] = "published"
        with (
            mock.patch.object(settings, "db_path", "plainville.db"),
            self.assertRaisesRegex(RuntimeError, "explicit workflow"),
        ):
            migrations.persist_public_record(self.path, PublicRecordContract.model_validate(data))
        self.assert_hidden()

    def test_review_requires_human_checklist_sources_locators_and_dates(self):
        self.action("validate")
        good = self.request("approve").model_dump(mode="json")
        variants = []
        for field, value in (
            ("human_attested", False),
            ("checklist", {}),
            ("reviewed_sources", []),
            ("actor", " "),
        ):
            variants.append({**good, field: value})
        for field, value in (
            ("url", "https://example.com/wrong"),
            ("fingerprint_sha256", "0" * 64),
            ("locators", ["wrong segment"]),
            ("reviewed_on", "2099-01-01"),
        ):
            data = json.loads(json.dumps(good))
            data["reviewed_sources"][0][field] = value
            variants.append(data)
        for data in variants:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.perform(ActionRequest.model_validate(data))
        self.assertEqual(len(self.rows("public_record_actions")), 1)

    def test_stale_candidate_hash_and_editorial_revision_require_fresh_approval(self):
        self.action("validate")
        self.action("approve")
        stale = self.request("publish")
        bad = stale.model_dump(mode="json")
        bad["candidate_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "hash changed"):
            self.perform(ActionRequest.model_validate(bad))
        data = self.packet()["candidate"]
        data["headline"] = "SyntheticAmberReplacement"
        self.action("revise", revision=PublicRecordContract.model_validate(data))
        with self.assertRaisesRegex(ValueError, "stale candidate"):
            self.perform(stale)
        self.action("validate")
        with self.assertRaisesRegex(ValueError, "separate approval"):
            self.action("publish")

    def test_changed_private_source_rejects_publication_atomically(self):
        self.action("validate")
        self.action("approve")
        request = self.request("publish")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(
                "UPDATE documents SET content_text='Changed synthetic evidence' WHERE id=177"
            )
        before = self.path.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "identity mismatch"):
            self.perform(request)
        self.assertEqual(before, self.path.read_bytes())
        self.assert_hidden()

    def test_withdrawal_succeeds_after_private_source_drift(self):
        self.publish()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE documents SET content_text='Source changed' WHERE id=177")
        self.action("withdraw", public_note="Source review pending.", public_note_approved=True)
        self.assert_hidden()
        self.assertEqual(
            self.client.get("/meetings/177").headers["X-Public-Record-Status"],
            "persistent-record-withdrawn",
        )

    def test_initial_preparation_is_audited_and_repeatable(self):
        from pipeline.public_record_workflow import prepare_draft

        with mock.patch.object(settings, "db_path", "plainville.db"):
            migrations.rollback_migrations(self.path)
            migrations.apply_migrations(self.path)
            event = prepare_draft(
                self.path, self.draft, "synthetic-prepare", "Synthetic preparation"
            )
            self.assertEqual(
                event,
                prepare_draft(self.path, self.draft, "synthetic-prepare", "Synthetic preparation"),
            )
            with self.assertRaisesRegex(ValueError, "already used"):
                prepare_draft(self.path, self.draft, "synthetic-prepare", "Different reason")
        self.assertEqual(len(self.rows("public_record_actions")), 1)
        self.assertEqual(event.request.actor, "SIMULATED preparer")
        self.publish()

    def test_illegal_state_transitions_and_cross_identity_revision(self):
        for action in ("correct", "withdraw", "restore", "publish", "request_changes"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.action(action)
        self.action("validate")
        with self.assertRaisesRegex(ValueError, "requires a draft"):
            self.action("validate")
        data = self.packet()["candidate"]
        data["record_key"] = "different-record"
        with self.assertRaisesRegex(ValueError, "preserve record"):
            self.action("revise", revision=PublicRecordContract.model_validate(data))

    def test_missing_action_schema_and_forged_publication_fail_closed(self):
        self.publish()
        from api.public_schema import _objects, load_migrations

        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DROP TRIGGER public_record_actions_no_delete")
            conn.execute("DELETE FROM public_record_actions WHERE id=2")
        self.assertEqual(
            self.client.get("/meetings/177").headers["X-Public-Record-Status"],
            "persistent-schema-invalid",
        )
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(_objects(load_migrations())["public_record_actions_no_delete"][1])
        self.assertEqual(
            self.client.get("/meetings/177").headers["X-Public-Record-Status"],
            "persistent-action-invalid",
        )
        self.assert_hidden()

    def test_deleted_intermediate_action_is_detected_by_audit_hash_chain(self):
        self.publish()
        from api.public_schema import _objects, load_migrations

        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DROP TRIGGER public_record_actions_no_delete")
            conn.execute("DELETE FROM public_record_actions WHERE id=1")
            conn.execute(_objects(load_migrations())["public_record_actions_no_delete"][1])
        self.assertEqual(
            self.client.get("/meetings/177").headers["X-Public-Record-Status"],
            "persistent-action-invalid",
        )
        self.assert_hidden()

    def test_recording_only_publication_without_document_rows_is_searchable(self):
        with mock.patch.object(settings, "db_path", "plainville.db"):
            migrations.rollback_migrations(self.path)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DELETE FROM summaries")
            conn.execute("DELETE FROM documents")
        data = self.draft.model_dump(mode="json")
        source = data["provenance"]["sources"][-1]
        data["provenance"]["sources"] = [source]
        data["evidence_basis"].update(kind="recording", source_keys=[source["source_key"]])
        data["citations"] = [data["citations"][-1]]
        data["important_items"] = [data["important_items"][-1]]
        data["completeness"]["agenda"] = dict(
            status="not_found", source_keys=[], note="No agenda in this synthetic fixture."
        )
        with mock.patch.object(settings, "db_path", "plainville.db"):
            migrations.apply_migrations(self.path)
            migrations.persist_public_record(self.path, PublicRecordContract.model_validate(data))
        self.publish()
        self.assertIn("/meetings/177", self.search("SyntheticCobaltClaim"))
        self.assertIn(
            "/meetings/177", self.client.get("/bodies/Plainville%20School%20Committee").text
        )

    def test_publish_rejects_editorial_payload_and_unapproved_public_note(self):
        self.action("validate")
        self.action("approve")
        with self.assertRaisesRegex(ValueError, "cannot change editorial"):
            self.action(
                "publish", revision=PublicRecordContract.model_validate(self.packet()["candidate"])
            )
        with self.assertRaisesRegex(ValueError, "separate human approval"):
            self.action("publish", public_note="Unapproved note")

    def _source_listing_fixture(self, *, origin="meeting_video", documents=True, recording=True):
        with mock.patch.object(settings, "db_path", "plainville.db"):
            migrations.assert_disposable_database(self.path)
            migrations.rollback_migrations(self.path)
        data = self.fixture._record(include_recording=recording).model_dump(mode="json")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            # Reset only synthetic rows between subcases, after removing public references.
            with closing(migrations._read_only_connection(self.fixture.source_path)) as original:
                for table in ("summaries", "documents", "meeting_recordings", "meeting_videos"):
                    conn.execute(f"DELETE FROM {table}")
                    for row in original.execute(f"SELECT * FROM {table}"):
                        columns = ", ".join(row.keys())
                        placeholders = ", ".join("?" for _ in row)
                        conn.execute(
                            f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(row)
                        )
            if not documents:
                conn.execute("DELETE FROM summaries")
                conn.execute("DELETE FROM documents")
            if origin == "meeting_recording":
                conn.execute(
                    "INSERT OR REPLACE INTO meeting_recordings "
                    "(id, body_slug, meeting_date, title, provider, provider_id, page_url, "
                    "first_seen_at) SELECT id, body_slug, meeting_date, title, video_provider, "
                    "provider_id, source_url, first_seen_at FROM meeting_videos WHERE id=177"
                )
                conn.row_factory = sqlite3.Row
                row = conn.execute("SELECT * FROM meeting_recordings WHERE id=177").fetchone()
                data["provenance"]["sources"][-1].update(
                    origin={"origin_type": origin, "meeting_recording_id": 177},
                    fingerprint_sha256=migrations.source_origin_fingerprint(origin, row),
                )
        if not documents:
            source = data["provenance"]["sources"][-1]
            data["provenance"]["sources"] = [source]
            data["evidence_basis"].update(kind="recording", source_keys=[source["source_key"]])
            data["citations"] = [data["citations"][-1]]
            data["important_items"] = [data["important_items"][-1]]
            data["completeness"]["agenda"] = dict(
                status="not_found", source_keys=[], note="Synthetic recording-only fixture."
            )
        data.update(publication_state="draft", headline="SyntheticCobaltClaim")
        data["overview"] = "HiddenOverviewSentinel"
        data["citations"][0]["supports"] = "HiddenCitationSentinel"
        self.draft = PublicRecordContract.model_validate(data)
        with mock.patch.object(settings, "db_path", "plainville.db"):
            migrations.apply_migrations(self.path)
            migrations.persist_public_record(self.path, self.draft)
        return data["provenance"]["sources"][-1]["source_url"]

    def _withdraw_for_source_listing(self):
        self.action("validate")
        self.action("approve", review_notes="HiddenReviewSentinel")
        self.action("publish")
        self.action(
            "withdraw",
            reason="HiddenReasonSentinel",
            public_note="Source review pending.",
            public_note_approved=True,
        )

    def test_recording_only_withdrawal_and_later_draft_retain_both_origin_types(self):
        for origin in ("meeting_video", "meeting_recording"):
            with self.subTest(origin=origin):
                url = self._source_listing_fixture(origin=origin, documents=False)
                self._withdraw_for_source_listing()
                for later_draft in (False, True):
                    if later_draft:
                        self.action("revise")
                    before = self.path.read_bytes()
                    page = self.client.get("/meetings/177")
                    self.assertEqual(
                        page.headers["X-Public-Record-Status"], "persistent-record-withdrawn"
                    )
                    self.assertIn(url, page.text)
                    self.assertIn("Official recordings", page.text)
                    for token in (
                        "SyntheticCobaltClaim",
                        "HiddenOverviewSentinel",
                        "HiddenCitationSentinel",
                        "HiddenReviewSentinel",
                        "HiddenReasonSentinel",
                        "Private summary",
                    ):
                        self.assertNotIn(token, page.text)
                        self.assertNotIn('href="/meetings/177"', self.search(token))
                    self.assertEqual(before, self.path.read_bytes())

    def test_suppressed_document_only_and_mixed_source_listings(self):
        for recording in (False, True):
            with self.subTest(recording=recording):
                self._source_listing_fixture(recording=recording)
                self._withdraw_for_source_listing()
                page = self.client.get("/meetings/177").text
                self.assertIn("https://go.boarddocs.com/", page)
                self.assertEqual("Open official recording" in page, recording)
                self.assert_hidden()

    def test_recording_metadata_does_not_depend_on_contract_or_action_payloads(self):
        from api.public_record_sources import load_official_recordings

        url = self._source_listing_fixture()
        self._withdraw_for_source_listing()
        conn = self.fixture._remove_version_update_trigger()
        conn.execute("UPDATE public_record_versions SET content_json='{}' WHERE version_number=4")
        conn.commit()
        conn.close()
        self.fixture._restore_version_update_trigger()
        page = self.client.get("/meetings/177")
        self.assertEqual(page.headers["X-Public-Record-Status"], "persistent-content-invalid")
        self.assertIn(url, page.text)
        self.assertNotIn("HiddenCitationSentinel", page.text)
        db = ReadOnlyDB(str(self.path))
        db.connect()
        try:
            queries = []
            db._conn.set_trace_callback(queries.append)
            rows = load_official_recordings(db, 177)
            self.assertEqual(rows, [{"title": "September 3 meeting recording", "source_url": url}])
            self.assertFalse(any("content_json" in sql or "payload_json" in sql for sql in queries))
        finally:
            db.close()

    def test_recording_listing_rejects_private_origin_drift_and_missing_origin(self):
        for origin, table in (
            ("meeting_video", "meeting_videos"),
            ("meeting_recording", "meeting_recordings"),
        ):
            url = self._source_listing_fixture(origin=origin)
            self._withdraw_for_source_listing()
            with closing(sqlite3.connect(self.path)) as conn, conn:
                conn.row_factory = sqlite3.Row
                original = dict(conn.execute(f"SELECT * FROM {table} WHERE id=177").fetchone())
                for field, value in (
                    ("body_slug", "Wrong body"),
                    ("meeting_date", "2026-09-04"),
                    ("title", "Wrong title"),
                    ("provider_id", "wrong-provider"),
                    ("first_seen_at", "2026-09-05 08:00:00"),
                ):
                    with self.subTest(origin=origin, field=field):
                        conn.execute(f"UPDATE {table} SET {field}=? WHERE id=177", (value,))
                        conn.commit()
                        self.assertNotIn(url, self.client.get("/meetings/177").text)
                        conn.execute(
                            f"UPDATE {table} SET {field}=? WHERE id=177", (original[field],)
                        )
                        conn.commit()
                conn.execute(f"DELETE FROM {table} WHERE id=177")
                conn.commit()
                self.assertNotIn(url, self.client.get("/meetings/177").text)

    def test_recording_listing_rejects_even_consistently_rewritten_unsafe_urls(self):
        from api.public_schema import _objects, load_migrations

        for origin, table, column in (
            ("meeting_video", "meeting_videos", "source_url"),
            ("meeting_recording", "meeting_recordings", "page_url"),
        ):
            self._source_listing_fixture(origin=origin)
            self._withdraw_for_source_listing()
            for url in (
                "javascript:alert(1)",
                "https://example.invalid/recording",
                "https://videoplayer.telvue.com:444/recording",
                "https://user@videoplayer.telvue.com/recording",
            ):
                with (
                    self.subTest(origin=origin, url=url),
                    closing(sqlite3.connect(self.path)) as conn,
                    conn,
                ):
                    conn.row_factory = sqlite3.Row
                    conn.execute(f"UPDATE {table} SET {column}=? WHERE id=177", (url,))
                    row = conn.execute(f"SELECT * FROM {table} WHERE id=177").fetchone()
                    fingerprint = migrations.source_origin_fingerprint(origin, row)
                    conn.execute("DROP TRIGGER public_sources_no_update")
                    conn.execute(
                        "UPDATE public_sources SET source_url=?, fingerprint_sha256=? "
                        "WHERE source_kind='recording'",
                        (url, fingerprint),
                    )
                    conn.execute(_objects(load_migrations())["public_sources_no_update"][1])
                    conn.commit()
                    page = self.client.get("/meetings/177").text
                    self.assertNotIn("Open official recording", page)
                    self.assertNotIn(url, page)

    def test_recording_listing_requires_exact_unambiguous_meeting_and_source_links(self):
        url = self._source_listing_fixture()
        self._withdraw_for_source_listing()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            for sql, undo in (
                (
                    "UPDATE public_meeting_sources SET matching_state='ambiguous'",
                    "UPDATE public_meeting_sources SET matching_state='matched'",
                ),
                (
                    "UPDATE public_meeting_sources SET matching_state='rejected'",
                    "UPDATE public_meeting_sources SET matching_state='matched'",
                ),
                (
                    "UPDATE public_meeting_legacy_links SET link_kind='split'",
                    "UPDATE public_meeting_legacy_links SET link_kind='exact'",
                ),
                (
                    "UPDATE public_meeting_legacy_links SET link_kind='ambiguous'",
                    "UPDATE public_meeting_legacy_links SET link_kind='exact'",
                ),
                (
                    "UPDATE meetings SET meeting_date='2026-09-05' WHERE id=177",
                    "UPDATE meetings SET meeting_date='2026-09-03' WHERE id=177",
                ),
                (
                    "UPDATE meetings SET body_slug='Wrong body' WHERE id=177",
                    "UPDATE meetings SET body_slug='Plainville School Committee' WHERE id=177",
                ),
            ):
                with self.subTest(sql=sql):
                    conn.execute(sql)
                    conn.commit()
                    self.assertNotIn(url, self.client.get("/meetings/177").text)
                    conn.execute(undo)
                    conn.commit()
            conn.execute(
                "INSERT INTO public_meetings SELECT 2, 'synthetic-other-session', "
                "public_body_id, meeting_date, 'Other session', created_at "
                "FROM public_meetings WHERE id=1"
            )
            conn.execute(
                "INSERT INTO public_meeting_sources SELECT 2, public_source_id, source_role, "
                "matching_state, locator_scheme, linked_at FROM public_meeting_sources "
                "WHERE public_meeting_id=1"
            )
            conn.commit()
            self.assertNotIn(url, self.client.get("/meetings/177").text)
            conn.execute("DELETE FROM public_meeting_sources WHERE public_meeting_id=2")
            conn.execute(
                "INSERT INTO public_meeting_legacy_links SELECT 2, 2, 177, 'split', linked_at "
                "FROM public_meeting_legacy_links WHERE id=1"
            )
            conn.commit()
            self.assertNotIn(url, self.client.get("/meetings/177").text)

            # A dangling competing link is also ambiguous; an inner join must not erase it.
            conn.execute("UPDATE public_meeting_legacy_links SET public_meeting_id=999 WHERE id=2")
            conn.commit()
            self.assertNotIn(url, self.client.get("/meetings/177").text)

    def test_transaction_failure_rolls_back_snapshot_and_action(self):
        self.action("validate")
        self.action("approve")
        request = self.request("publish")
        versions = self.rows("public_record_versions")
        actions = self.rows("public_record_actions")
        from pipeline import public_record_workflow as workflow

        original = workflow._chain
        calls = 0

        def fail_final(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("synthetic failure after event insert")
            return original(*args)

        with mock.patch.object(workflow, "_chain", side_effect=fail_final):
            with self.assertRaisesRegex(RuntimeError, "synthetic failure"):
                self.perform(request)
        self.assertEqual(versions, self.rows("public_record_versions"))
        self.assertEqual(actions, self.rows("public_record_actions"))
        self.assert_hidden()
        self.perform(request)

    def test_idempotent_repeat_and_conflicting_request_id(self):
        self.action("validate")
        self.action("approve")
        request = self.request("publish")
        first = self.perform(request)
        before = self.path.read_bytes()
        self.assertEqual(self.perform(request), first)
        self.assertEqual(before, self.path.read_bytes())
        data = request.model_dump(mode="json")
        data["reason"] = "conflicting reuse"
        with self.assertRaisesRegex(ValueError, "already used"):
            self.perform(ActionRequest.model_validate(data))

    def test_correction_withdrawal_later_draft_and_restoration(self):
        self.publish()
        data = self.packet()["candidate"]
        data["headline"] = "SyntheticAmberReplacement"
        self.action("correct", revision=PublicRecordContract.model_validate(data))
        self.assertIn("SyntheticCobaltClaim", self.client.get("/meetings/177").text)
        self.assertNotIn("/meetings/177", self.search("SyntheticAmberReplacement"))
        self.action("validate")
        self.action("approve")
        with self.assertRaisesRegex(ValueError, "public note"):
            self.action("publish")
        self.action(
            "publish",
            public_note="Reviewed correction of the synthetic fixture.",
            public_note_approved=True,
        )
        page = self.client.get("/meetings/177").text
        self.assertIn("SyntheticAmberReplacement", page)
        self.assertNotIn("SyntheticCobaltClaim", page)
        self.assertNotIn("/meetings/177", self.search("SyntheticCobaltClaim"))
        self.action(
            "withdraw",
            reason="PrivateScarletConcern",
            public_note="Withdrawn pending source review.",
            public_note_approved=True,
        )
        self.assert_hidden("SyntheticAmberReplacement")
        page = self.client.get("/meetings/177").text
        self.assertIn("Record withdrawn", page)
        self.assertIn("Withdrawn pending source review", page)
        self.assertNotIn("PrivateScarletConcern", page)
        self.action("revise")
        self.assert_hidden("SyntheticAmberReplacement")
        self.assertEqual(
            self.client.get("/meetings/177").headers["X-Public-Record-Status"],
            "persistent-record-withdrawn",
        )
        self.action("validate")
        with self.assertRaisesRegex(ValueError, "separate approval"):
            self.action("restore", public_note="Restored after review.", public_note_approved=True)
        self.action("approve")
        self.action("restore", public_note="Restored after review.", public_note_approved=True)
        page = self.client.get("/meetings/177").text
        self.assertIn("SyntheticAmberReplacement", page)
        self.assertIn("Restored after review", page)
        self.assertIn("Withdrawn pending source review", page)
        self.assertEqual(self.client.get("/meetings/177/versions/3").status_code, 404)

    def test_request_changes_appends_private_draft_and_invalidates_approval(self):
        self.action("validate")
        self.action("approve")
        before = self.rows("public_record_versions")
        self.action("request_changes", reason="SIMULATED: verify the vote locator.")
        self.assertEqual(self.packet()["candidate"]["publication_state"], "draft")
        self.assertEqual(self.rows("public_record_versions")[:-1], before)
        self.action("validate")
        with self.assertRaisesRegex(ValueError, "separate approval"):
            self.action("publish")

    def test_invalid_later_draft_and_action_evidence_suppress_all_surfaces(self):
        self.publish()
        self.action("revise")
        conn = self.fixture._remove_version_update_trigger()
        conn.execute("UPDATE public_record_versions SET content_json='{}' WHERE version_number=4")
        conn.commit()
        conn.close()
        self.fixture._restore_version_update_trigger()
        self.assertEqual(
            self.client.get("/meetings/177").headers["X-Public-Record-Status"],
            "persistent-content-invalid",
        )
        self.assert_hidden()

    def test_audit_corruption_suppresses_generated_text(self):
        self.publish()
        from api.public_schema import _objects, load_migrations

        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DROP TRIGGER public_record_actions_no_update")
            conn.execute("UPDATE public_record_actions SET payload_json='{}' WHERE id=2")
            conn.execute(_objects(load_migrations())["public_record_actions_no_update"][1])
        self.assertEqual(
            self.client.get("/meetings/177").headers["X-Public-Record-Status"],
            "persistent-action-invalid",
        )
        self.assert_hidden()

    def test_public_reads_are_query_only_and_private_data_unchanged(self):
        self.publish()
        before = self.path.read_bytes()
        for url in (
            "/",
            "/meetings/177",
            "/search?q=SyntheticCobaltClaim",
            "/bodies/Plainville%20School%20Committee",
            "/corrections",
        ):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(before, self.path.read_bytes())
        db = ReadOnlyDB(str(self.path))
        db.connect()
        try:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM public_record_actions")
        finally:
            db.close()
        with mock.patch.object(settings, "db_path", "plainville.db"):
            report = migrations.inspect_rehearsal(self.path)
        self.assertTrue(report["private_unchanged"])

    def test_action_and_snapshot_history_cannot_be_updated_or_deleted(self):
        self.publish()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            for table in ("public_record_actions", "public_record_versions", "public_sources"):
                for sql in (f"DELETE FROM {table}", f"UPDATE {table} SET id=id"):
                    with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                        conn.execute(sql)

    def test_legacy_summary_matching_is_removed(self):
        self.assertNotIn("/meetings/177", self.search("Private summary"))
        self.assertNotIn("Private summary", self.client.get("/meetings/177").text)
        self.publish()
        self.assertNotIn("/meetings/177", self.search("Private summary"))

    def test_corrections_contact_is_optional_and_escaped(self):
        self.assertIn("Contact pending", self.client.get("/corrections").text)
        with mock.patch.object(settings, "corrections_email", "synthetic@example.invalid"):
            page = self.client.get("/corrections").text
        self.assertIn("mailto:synthetic@example.invalid", page)
        with self.assertRaises(ValueError):
            Settings(_env_file=None, corrections_email="bad@example.org?subject=evil")

    def test_absent_storage_requires_both_local_configuration_flags(self):
        with mock.patch.object(settings, "db_path", "plainville.db"):
            migrations.rollback_migrations(self.path)
        for environment, demo, expected in (
            ("production", False, False),
            ("production", True, False),
            ("local", False, False),
            ("local", True, True),
        ):
            with (
                self.subTest(environment=environment, demo=demo),
                mock.patch.multiple(
                    settings, environment=environment, local_public_record_demo=demo
                ),
                mock.patch("api.routes.public.load_public_record", return_value=None) as fallback,
            ):
                self.client.get("/meetings/177")
                self.assertEqual(fallback.called, expected)
