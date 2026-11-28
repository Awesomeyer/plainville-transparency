from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.config import settings
from api.db import ReadOnlyDB
from api.main import app
from api.persistent_public_records import load_persisted_public_record
from api.public_record_contract import (
    PublicRecordContract,
    canonical_contract_json,
    contract_sha256,
)
from api.public_record_view import view_record
from pipeline.db import DB
from pipeline.public_record_migrations import (
    MEETING_177_CONTRACT,
    MIGRATIONS_DIR,
    REPO_ROOT,
    RehearsalSafetyError,
    apply_migrations,
    create_disposable_copy,
    filesystem_identity,
    inspect_rehearsal,
    marker_path,
    persist_public_record,
    rollback_migrations,
    source_origin_fingerprint,
)
from tests.public_record_test_support import act, approve_and_publish


class PublicRecordContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.payload = json.loads(MEETING_177_CONTRACT.read_text(encoding="utf-8"))

    def test_contract_has_all_approved_sections_and_stable_fingerprint(self) -> None:
        record = PublicRecordContract.model_validate(self.payload)

        expected = {
            "contract_version",
            "record_key",
            "record_version",
            "meeting",
            "headline",
            "overview",
            "important_items",
            "decisions",
            "votes",
            "actions",
            "topics",
            "caveats",
            "citations",
            "evidence_basis",
            "completeness",
            "ai_disclosure",
            "provenance",
            "publication_state",
        }
        self.assertEqual(set(PublicRecordContract.model_json_schema()["properties"]), expected)
        self.assertEqual(
            contract_sha256(record),
            hashlib.sha256(canonical_contract_json(record).encode("utf-8")).hexdigest(),
        )
        self.assertEqual(contract_sha256(record), contract_sha256(record))

    def test_contract_rejects_unknown_fields_and_broken_citation_links(self) -> None:
        self.payload["unexpected"] = "not allowed"
        with self.assertRaises(ValidationError):
            PublicRecordContract.model_validate(self.payload)

        self.payload.pop("unexpected")
        self.payload["important_items"][0]["citation_ids"] = ["missing-citation"]
        with self.assertRaises(ValidationError):
            PublicRecordContract.model_validate(self.payload)

    def test_agenda_only_contract_cannot_claim_established_outcomes(self) -> None:
        self.payload["votes"] = {
            "status": "established",
            "summary": "A vote occurred.",
            "items": [
                {
                    "statement": "The motion passed.",
                    "citation_ids": ["agenda-11-a"],
                }
            ],
        }
        with self.assertRaisesRegex(ValidationError, "agenda-only records cannot establish"):
            PublicRecordContract.model_validate(self.payload)

    def test_contract_rejects_unapproved_source_url_and_bad_fingerprint(self) -> None:
        source = self.payload["provenance"]["sources"][0]
        source["source_url"] = "https://example.com/not-official"
        source["fingerprint_sha256"] = "not-a-hash"
        with self.assertRaises(ValidationError):
            PublicRecordContract.model_validate(self.payload)

    def test_contract_rejects_document_recording_origin_confusion(self) -> None:
        source = self.payload["provenance"]["sources"][0]
        source["source_kind"] = "recording"
        source["fingerprint_kind"] = "metadata_sha256"
        with self.assertRaisesRegex(ValidationError, "document origins require"):
            PublicRecordContract.model_validate(self.payload)

    def test_evidence_kind_matches_distinct_referenced_source_kinds(self) -> None:
        from copy import deepcopy

        for count in (1, 2):
            with self.subTest(agenda_sources=count):
                payload = deepcopy(self.payload)
                if count == 2:
                    source = deepcopy(payload["provenance"]["sources"][0])
                    source["source_key"] = "second-agenda"
                    payload["provenance"]["sources"].append(source)
                    payload["evidence_basis"]["source_keys"].append("second-agenda")
                payload["evidence_basis"]["kind"] = "mixed"
                with self.assertRaises(ValidationError):
                    PublicRecordContract.model_validate(payload)
                payload["decisions"] = {
                    "status": "established",
                    "summary": "Decision recorded.",
                    "items": [
                        {"statement": "The handbook was approved.", "citation_ids": ["agenda-11-a"]}
                    ],
                }
                with self.assertRaises(ValidationError):
                    PublicRecordContract.model_validate(payload)

    def test_evidence_labels_completeness_and_calendar_date_agree(self) -> None:
        from copy import deepcopy

        for kind in ("packet", "minutes", "recording"):
            payload = deepcopy(self.payload)
            payload["evidence_basis"]["kind"] = kind
            with self.subTest(kind=kind), self.assertRaises(ValidationError):
                PublicRecordContract.model_validate(payload)
        payload = deepcopy(self.payload)
        payload["completeness"]["minutes"] = payload["completeness"]["agenda"]
        with self.assertRaisesRegex(ValidationError, "completeness sources"):
            PublicRecordContract.model_validate(payload)
        payload = deepcopy(self.payload)
        payload["meeting"]["meeting_date"] = "2026-02-30"
        with self.assertRaises(ValidationError):
            PublicRecordContract.model_validate(payload)

    def _post_meeting_claim_payload(self, kind, section, status="established") -> dict:
        from copy import deepcopy

        payload = deepcopy(self.payload)
        source = deepcopy(payload["provenance"]["sources"][0])
        source.update(source_key="official-post-meeting", source_kind=kind)
        if kind == "recording":
            source.update(
                origin={"origin_type": "meeting_video", "meeting_video_id": 177},
                fingerprint_kind="metadata_sha256",
            )
        else:
            source["origin"]["document_id"] = 178
        payload["provenance"]["sources"].append(source)
        payload["completeness"][kind] = {
            "status": "available",
            "source_keys": [source["source_key"]],
            "note": "Synthetic official post-meeting source.",
        }
        payload["citations"].append(
            {
                "citation_id": "post-meeting",
                "source_key": source["source_key"],
                "locator": "Official source section 1",
                "supports": "Synthetic claim support.",
            }
        )
        if section == "important_items":
            payload[section].append(
                {
                    "title": "Recorded business",
                    "detail": "Synthetic claim.",
                    "citation_ids": ["post-meeting"],
                }
            )
        else:
            payload[section] = {
                "status": status,
                "summary": "Synthetic outcome.",
                "items": [{"statement": "Synthetic approval.", "citation_ids": ["post-meeting"]}],
            }
        return payload

    def test_claim_and_outcome_sources_must_be_in_declared_basis(self) -> None:
        for kind in ("minutes", "recording"):
            for section in ("important_items", "decisions", "votes", "actions"):
                for status in ("established", "partially_established"):
                    with self.subTest(kind=kind, section=section, status=status):
                        payload = self._post_meeting_claim_payload(kind, section, status)
                        with self.assertRaisesRegex(
                            ValidationError, r"evidence_basis.source_keys.*official-post-meeting"
                        ):
                            PublicRecordContract.model_validate(payload)

    def test_complete_mixed_basis_accepts_claims_and_outcomes(self) -> None:
        for kind in ("minutes", "recording"):
            for section in ("important_items", "decisions", "votes", "actions"):
                for status in ("established", "partially_established"):
                    with self.subTest(kind=kind, section=section, status=status):
                        payload = self._post_meeting_claim_payload(kind, section, status)
                        payload["evidence_basis"]["source_keys"].append("official-post-meeting")
                        payload["evidence_basis"]["kind"] = "mixed"
                        record = PublicRecordContract.model_validate(payload)
                        self.assertEqual(record.evidence_basis.kind, "mixed")
                        # Including all sources still requires the correct classification.
                        payload["evidence_basis"]["kind"] = "agenda"
                        with self.assertRaisesRegex(
                            ValidationError, "distinct referenced source kinds"
                        ):
                            PublicRecordContract.model_validate(payload)

    def test_completeness_only_source_does_not_force_mixed_basis(self) -> None:
        for kind in ("minutes", "recording"):
            with self.subTest(kind=kind):
                payload = self._post_meeting_claim_payload(kind, "important_items")
                payload["important_items"].pop()
                payload["citations"].pop()
                record = PublicRecordContract.model_validate(payload)
                self.assertEqual(record.evidence_basis.kind, "agenda")
                self.assertEqual(len(record.provenance.sources), 2)
                self.assertEqual(len(record.evidence_basis.source_keys), 1)

    def test_same_kind_claim_source_still_requires_its_exact_basis_key(self) -> None:
        payload = self._post_meeting_claim_payload("agenda", "important_items")
        with self.assertRaisesRegex(ValidationError, "missing: official-post-meeting"):
            PublicRecordContract.model_validate(payload)
        payload["evidence_basis"]["source_keys"].append("official-post-meeting")
        record = PublicRecordContract.model_validate(payload)
        self.assertEqual(record.evidence_basis.kind, "agenda")
        payload["evidence_basis"]["kind"] = "mixed"
        with self.assertRaisesRegex(ValidationError, "distinct referenced source kinds"):
            PublicRecordContract.model_validate(payload)

    def test_single_kind_basis_accepts_correctly_declared_evidence(self) -> None:
        from copy import deepcopy

        for kind in ("agenda", "packet", "minutes", "recording"):
            with self.subTest(kind=kind):
                payload = deepcopy(self.payload)
                source = payload["provenance"]["sources"][0]
                source["source_kind"] = kind
                if kind == "recording":
                    source.update(
                        origin={"origin_type": "meeting_video", "meeting_video_id": 177},
                        fingerprint_kind="metadata_sha256",
                    )
                available = payload["completeness"]["agenda"]
                payload["completeness"]["agenda"] = {
                    "status": "not_found",
                    "source_keys": [],
                    "note": "No agenda in this fixture.",
                }
                payload["completeness"][kind] = available
                payload["evidence_basis"]["kind"] = kind
                if kind in ("minutes", "recording"):
                    for section in ("decisions", "votes", "actions"):
                        payload[section] = {
                            "status": "established",
                            "summary": "Synthetic outcome.",
                            "items": [
                                {
                                    "statement": "Synthetic approval.",
                                    "citation_ids": ["agenda-11-a"],
                                }
                            ],
                        }
                record = PublicRecordContract.model_validate(payload)
                self.assertEqual(record.evidence_basis.kind, kind)

    def test_each_outcome_needs_post_meeting_citation(self) -> None:
        from copy import deepcopy

        for kind in ("agenda", "packet", "minutes", "recording"):
            for section in ("decisions", "votes", "actions"):
                for status in ("established", "partially_established"):
                    with self.subTest(kind=kind, section=section, status=status):
                        payload = deepcopy(self.payload)
                        source = deepcopy(payload["provenance"]["sources"][0])
                        source.update(source_key="support", source_kind=kind)
                        if kind == "recording":
                            source.update(
                                origin={"origin_type": "meeting_video", "meeting_video_id": 1},
                                fingerprint_kind="metadata_sha256",
                            )
                        payload["provenance"]["sources"].append(source)
                        payload["evidence_basis"].update(
                            kind="agenda" if kind == "agenda" else "mixed",
                            source_keys=[*payload["evidence_basis"]["source_keys"], "support"],
                        )
                        payload["citations"].append(
                            {
                                "citation_id": "support",
                                "source_key": "support",
                                "locator": "Section 1",
                                "supports": "Outcome.",
                            }
                        )
                        payload[section] = {
                            "status": status,
                            "summary": "Outcome recorded.",
                            "items": [
                                {
                                    "statement": "The motion passed.",
                                    "citation_ids": ["agenda-11-a", "support"],
                                }
                            ],
                        }
                        if kind in ("agenda", "packet"):
                            with self.assertRaises(ValidationError):
                                PublicRecordContract.model_validate(payload)
                        else:
                            PublicRecordContract.model_validate(payload)
                            payload[section]["items"].append(
                                {
                                    "statement": "Unsubstantiated second item.",
                                    "citation_ids": ["agenda-11-a"],
                                }
                            )
                            with self.assertRaises(ValidationError):
                                PublicRecordContract.model_validate(payload)


class PublicRecordMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.temp_path = Path(self._tmp.name)
        self.source_path = self.temp_path / "private-source.db"
        self.copy_path = self.temp_path / "phase2-copy.db"
        self.fixture_content = "Official agenda fixture"
        with DB(str(self.source_path)) as db:
            db.execute(
                "INSERT INTO bodies (slug, display_name) VALUES (?, ?)",
                ("Plainville School Committee", "Plainville School Committee"),
            )
            db.execute(
                "INSERT INTO meetings (id, body_slug, meeting_date) VALUES (177, ?, ?)",
                ("Plainville School Committee", "2026-09-03"),
            )
            db.execute(
                """
                INSERT INTO documents
                    (id, body_slug, meeting_id, meeting_date, doc_type, title, source_url,
                     document_format, fetched_at, content_text, summarized, alerted)
                VALUES (177, ?, 177, ?, 'Agenda', ?, ?, 'html', ?, ?, 1, 0)
                """,
                (
                    "Plainville School Committee",
                    "2026-09-03",
                    "Regular Meeting followed by Executive Session",
                    "https://go.boarddocs.com/ma/plainville/Board.nsf/Public?open&id=DWWSJX72FA0A",
                    "2026-08-30 04:35:09",
                    self.fixture_content,
                ),
            )
            db.execute(
                """
                INSERT INTO summaries
                    (document_id, body_slug, meeting_date, summary_text, model_used,
                     digest_sent_at)
                VALUES (177, ?, ?, 'Private summary', 'fixture', '2026-09-04 08:00:00')
                """,
                ("Plainville School Committee", "2026-09-03"),
            )
            db.execute(
                "INSERT INTO meetings (id, body_slug, meeting_date) VALUES (178, ?, ?)",
                ("Plainville School Committee", "2026-09-04"),
            )
            db.execute(
                """
                INSERT INTO meeting_videos
                    (id, body_slug, meeting_date, title, source_url, video_provider,
                     provider_id, first_seen_at, last_seen_at, baseline_seen, digest_sent_at)
                VALUES (177, ?, ?, 'September 3 meeting recording',
                        'https://videoplayer.telvue.com/player/fixture/media/177',
                        'telvue', 'video-177', '2026-09-04 08:00:00',
                        '2026-09-04 08:00:00', 1, '2026-09-04 08:00:00')
                """,
                ("Plainville School Committee", "2026-09-03"),
            )
            db.commit()
        create_disposable_copy(self.source_path, self.copy_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _record(
        self,
        *,
        version: int = 1,
        include_recording: bool = False,
        recording_origin_id: int = 177,
    ) -> PublicRecordContract:
        payload = json.loads(MEETING_177_CONTRACT.read_text(encoding="utf-8"))
        payload["provenance"]["sources"][0]["fingerprint_sha256"] = hashlib.sha256(
            self.fixture_content.encode("utf-8")
        ).hexdigest()
        if include_recording:
            video_row = {
                "id": recording_origin_id,
                "body_slug": "Plainville School Committee",
                "meeting_date": "2026-09-03",
                "title": "September 3 meeting recording",
                "source_url": "https://videoplayer.telvue.com/player/fixture/media/177",
                "video_provider": "telvue",
                "provider_id": "video-177",
            }
            video_source = {
                "source_key": "telvue-recording-video-177",
                "origin": {
                    "origin_type": "meeting_video",
                    "meeting_video_id": recording_origin_id,
                },
                "source_kind": "recording",
                "title": video_row["title"],
                "source_url": video_row["source_url"],
                "fingerprint_kind": "metadata_sha256",
                "fingerprint_sha256": source_origin_fingerprint("meeting_video", video_row),
                "retrieved_at": "2026-09-04T08:00:00Z",
            }
            payload["provenance"]["sources"].append(video_source)
            payload["citations"].append(
                {
                    "citation_id": "recording-00-10",
                    "source_key": video_source["source_key"],
                    "locator": "Recording 00:10",
                    "supports": "An official meeting recording is available.",
                }
            )
            payload["important_items"].append(
                {
                    "title": "Official recording available",
                    "detail": "The official recording is linked as supporting evidence.",
                    "citation_ids": ["recording-00-10"],
                }
            )
            payload["evidence_basis"]["kind"] = "mixed"
            payload["evidence_basis"]["source_keys"].append(video_source["source_key"])
            payload["completeness"]["recording"] = {
                "status": "available",
                "source_keys": [video_source["source_key"]],
                "note": "Official recording is available as supporting evidence.",
            }
        if version > 1:
            payload["record_version"] = version
            payload["headline"] += f" (version {version})"
            payload["provenance"]["supersedes_record_version"] = version - 1
            payload["provenance"]["supersession_reason"] = "New official evidence reviewed."
        return PublicRecordContract.model_validate(payload)

    def _read_only(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.copy_path.as_uri() + "?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        return connection

    def _load_persisted(self) -> tuple[dict | None, str]:
        db = ReadOnlyDB(str(self.copy_path))
        db.connect()
        try:
            return load_persisted_public_record(db, 177)
        finally:
            db.close()

    def test_recording_availability_does_not_add_an_update_or_outcome(self) -> None:
        payload = self._record(include_recording=True).model_dump(mode="json")
        payload["important_items"].pop()
        payload["citations"].pop()
        payload["evidence_basis"] = self._record().evidence_basis.model_dump(mode="json")
        record = PublicRecordContract.model_validate(payload)

        view = view_record(record, {})

        self.assertEqual(view["meeting_updates"], [])
        self.assertEqual(view["outcomes"], [])
        recording = next(item for item in view["completeness"] if item["label"] == "Recording")
        self.assertEqual(recording["state"], "Available")

    def test_minutes_citation_adds_an_update_and_documents_a_vote(self) -> None:
        payload = self._record(include_recording=True).model_dump(mode="json")
        minutes = payload["provenance"]["sources"][-1]
        minutes.update(
            origin={"origin_type": "document", "document_id": 178},
            source_kind="minutes",
            title="September 3 meeting minutes",
            source_url="https://go.boarddocs.com/ma/plainville/Board.nsf/Public?open&id=minutes",
            fingerprint_kind="content_sha256",
            fingerprint_sha256=hashlib.sha256(b"Synthetic meeting minutes").hexdigest(),
        )
        minutes["source_key"] = "official-minutes"
        payload["evidence_basis"]["source_keys"][-1] = minutes["source_key"]
        payload["completeness"]["recording"] = self._record().completeness.recording.model_dump(
            mode="json"
        )
        payload["completeness"]["minutes"] = {
            "status": "available",
            "source_keys": [minutes["source_key"]],
            "note": "Official minutes document the vote.",
        }
        payload["citations"][-1] = {
            "citation_id": "minutes-4",
            "source_key": minutes["source_key"],
            "locator": "Minutes p. 4",
            "supports": "The committee discussed and approved the handbook.",
        }
        payload["important_items"][-1] = {
            "title": "Handbook discussion",
            "detail": "Members discussed the revised handbook.",
            "citation_ids": ["minutes-4"],
        }
        payload["votes"] = {
            "status": "established",
            "summary": "The minutes record the result.",
            "items": [
                {"statement": "The committee approved the handbook.", "citation_ids": ["minutes-4"]}
            ],
        }

        view = view_record(PublicRecordContract.model_validate(payload), {})

        self.assertEqual(
            [item["title"] for item in view["meeting_updates"]],
            ["Handbook discussion"],
        )
        self.assertEqual([outcome["label"] for outcome in view["outcomes"]], ["Votes"])
        self.assertEqual(view["outcomes"][0]["items"][0]["citations"][0]["locator"], "Minutes p. 4")

    def _remove_version_update_trigger(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.copy_path)
        connection.execute("DROP TRIGGER public_record_versions_no_update")
        return connection

    def _restore_version_update_trigger(self) -> None:
        from api.public_schema import _objects, load_migrations

        sql = _objects(load_migrations())["public_record_versions_no_update"][1]
        conn = sqlite3.connect(self.copy_path)
        try:
            conn.execute(sql)
            conn.commit()
        finally:
            conn.close()

    def test_contradictory_persisted_basis_fails_closed_on_loader_and_route(self) -> None:
        for claim_section in ("important_items", "decisions"):
            for version in (1, 2):
                with self.subTest(claim_section=claim_section, version=version):
                    self.copy_path = self.temp_path / f"basis-{claim_section}-{version}.db"
                    create_disposable_copy(self.source_path, self.copy_path)
                    apply_migrations(self.copy_path)
                    if version == 2:
                        persist_public_record(self.copy_path, self._record())
                    payload = self._record(version=version, include_recording=True).model_dump(
                        mode="json"
                    )
                    if claim_section == "decisions":
                        payload["important_items"].pop()  # Recording cited only by this outcome.
                        payload["decisions"] = {
                            "status": "established",
                            "summary": "Synthetic outcome.",
                            "items": [
                                {
                                    "statement": "Synthetic approval.",
                                    "citation_ids": ["recording-00-10"],
                                }
                            ],
                        }
                    persist_public_record(
                        self.copy_path, PublicRecordContract.model_validate(payload)
                    )
                    approve_and_publish(self.copy_path)
                    self.assertEqual(self._load_persisted()[1], "persistent-ready")
                    # Simulate an older contradictory stored record with consistent hashes and
                    # intact DDL, so only contract validation can detect the problem.
                    payload["evidence_basis"].update(
                        kind="agenda",
                        source_keys=[payload["provenance"]["sources"][0]["source_key"]],
                    )
                    content = json.dumps(
                        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                    )
                    conn = self._remove_version_update_trigger()
                    try:
                        conn.execute(
                            "UPDATE public_record_versions SET content_json=?, content_sha256=?, "
                            "evidence_basis='agenda' WHERE version_number=?",
                            (content, hashlib.sha256(content.encode("utf-8")).hexdigest(), version),
                        )
                        conn.commit()
                    finally:
                        conn.close()
                    self._restore_version_update_trigger()
                    before = self.copy_path.read_bytes()
                    with self.subTest(path="loader"):
                        self.assertEqual(
                            self._load_persisted(), (None, "persistent-content-invalid")
                        )
                    with self.subTest(path="route"):
                        with (
                            mock.patch.object(settings, "db_path", str(self.copy_path)),
                            mock.patch("api.routes.public.load_public_record") as prototype,
                        ):
                            response = TestClient(app).get("/meetings/177")
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(
                            response.headers["X-Public-Record-Status"], "persistent-content-invalid"
                        )
                        prototype.assert_not_called()
                        self.assertNotIn("Private summary", response.text)
                        self.assertNotIn("Synthetic approval.", response.text)
                        self.assertNotIn("Agenda-based", response.text)
                        self.assertIn("Record temporarily unavailable", response.text)
                    self.assertEqual(before, self.copy_path.read_bytes())

    def test_schema_damage_prevents_persistence_loading_and_fallback(self) -> None:
        damage = {
            "checksum": "UPDATE schema_migrations SET checksum = '"
            + "0" * 64
            + "' WHERE version=2",
            "name": "UPDATE schema_migrations SET name='renamed' WHERE version=2",
            "missing": "DELETE FROM schema_migrations WHERE version=2",
            "unknown": "INSERT INTO schema_migrations VALUES (999, 'unknown', '"
            + "0" * 64
            + "', 'now')",
            "no_metadata": "DROP TABLE schema_migrations",
            "malformed": "DROP TABLE schema_migrations; "
            "CREATE TABLE schema_migrations (bogus TEXT)",
            "duplicate": "ALTER TABLE schema_migrations RENAME TO old_metadata; "
            "CREATE TABLE schema_migrations AS SELECT * FROM old_metadata; "
            "INSERT INTO schema_migrations SELECT * FROM old_metadata",
            "table": "DROP TABLE public_record_topics",
            "column": "ALTER TABLE public_sources RENAME COLUMN title TO wrong_title",
            "trigger": "DROP TRIGGER public_sources_no_update",
            "fake_trigger": "DROP TRIGGER public_sources_no_update; "
            "CREATE TRIGGER public_sources_no_update BEFORE UPDATE ON public_sources "
            "BEGIN SELECT 1; END",
        }
        for label, sql in damage.items():
            with self.subTest(damage=label):
                self.copy_path = self.temp_path / f"damage-{label}.db"
                create_disposable_copy(self.source_path, self.copy_path)
                apply_migrations(self.copy_path)
                with sqlite3.connect(self.copy_path) as conn:
                    conn.executescript(sql)
                conn.close()
                before = self.copy_path.read_bytes()
                self.assertEqual(self._load_persisted(), (None, "persistent-schema-invalid"))
                with self.assertRaises(RuntimeError):
                    persist_public_record(self.copy_path, self._record())
                with mock.patch.object(settings, "db_path", str(self.copy_path)):
                    response = TestClient(app).get("/meetings/177")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.headers["X-Public-Record-Status"], "persistent-schema-invalid"
                )
                self.assertNotIn("Private summary", response.text)
                self.assertNotIn("Agenda-based preview", response.text)
                self.assertEqual(before, self.copy_path.read_bytes())

    def test_mixed_record_renders_source_specific_citations_and_outcomes(self) -> None:
        from bs4 import BeautifulSoup

        apply_migrations(self.copy_path)
        payload = self._record(include_recording=True).model_dump(mode="json")
        payload["decisions"] = {
            "status": "partially_established",
            "summary": "One decision is documented.",
            "items": [
                {
                    "statement": "The handbook was approved.",
                    "citation_ids": ["recording-00-10", "agenda-11-a"],
                }
            ],
        }
        payload["votes"] = {
            "status": "established",
            "summary": "One vote is documented.",
            "items": [
                {"statement": "The motion passed unanimously.", "citation_ids": ["recording-00-10"]}
            ],
        }
        payload["actions"] = {
            "status": "established",
            "summary": "One action is documented.",
            "items": [
                {
                    "statement": "Staff will distribute the handbook.",
                    "citation_ids": ["recording-00-10"],
                }
            ],
        }
        payload["important_items"].append(
            {
                "title": "Post-meeting clarification",
                "detail": "This context depends on the official recording.",
                "citation_ids": ["recording-00-10"],
            }
        )
        record = PublicRecordContract.model_validate(payload)
        persist_public_record(self.copy_path, record)
        approve_and_publish(self.copy_path)
        with mock.patch.object(settings, "db_path", str(self.copy_path)):
            response = TestClient(app).get("/meetings/177")
        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.text, "html.parser")
        cards = soup.select(".source-card")
        self.assertEqual(len(cards), 2)
        self.assertIn("The handbook was approved.", soup.get_text())
        self.assertIn("The motion passed unanimously.", soup.get_text())
        self.assertIn("Staff will distribute the handbook.", soup.get_text())
        self.assertNotIn("Outcomes not established", soup.get_text())
        self.assertNotIn("Source document 1", soup.get_text())
        sections = soup.select("#meeting-updates, #agenda-notes")
        self.assertEqual(
            [section["id"] for section in sections],
            [
                "meeting-updates",
                "agenda-notes",
            ],
        )
        updates, agenda = sections
        self.assertIn(record.important_items[0].title, agenda.get_text())
        self.assertNotIn("Post-meeting clarification", agenda.get_text())
        self.assertIn("Post-meeting clarification", updates.get_text())
        by_key = {c["data-source-key"]: c for c in cards}
        for citation in record.citations:
            links = soup.select(f'[data-citation-id="{citation.citation_id}"]')
            self.assertTrue(links)
            for link in links:
                self.assertEqual(link["href"], "#" + by_key[citation.source_key]["id"])
                self.assertEqual(link["data-source-key"], citation.source_key)
                self.assertIn(citation.locator, link.get_text())
                self.assertIn(citation.supports, link.parent.get_text())

    def test_meeting_page_adds_updates_when_revision_is_published(self) -> None:
        from bs4 import BeautifulSoup

        meeting_url = "/meetings/177"
        presentation = "Facilities reserve presentation"
        unresolved_vote = "The handbook vote outcome remains unverified."
        client = TestClient(app)
        self.addCleanup(client.close)

        def get(path, params=None):
            with mock.patch.object(settings, "db_path", str(self.copy_path)):
                response = client.get(path, params=params)
            self.assertEqual(response.status_code, 200)
            return BeautifulSoup(response.text, "html.parser")

        apply_migrations(self.copy_path)
        agenda_record = self._record()
        agenda_url = agenda_record.provenance.sources[0].source_url
        agenda_note = agenda_record.important_items[0].title
        persist_public_record(self.copy_path, agenda_record)
        approve_and_publish(self.copy_path)

        with self.subTest(stage="agenda only"):
            page = get(meeting_url)
            self.assertIn(agenda_url, [link.get("href") for link in page.select("header a")])
            notes = page.find("h2", string="Agenda notes")
            self.assertIsNotNone(notes)
            self.assertIn(agenda_note, notes.find_parent("section").get_text())
            self.assertIsNone(page.find("h2", string="Meeting updates"))

        revision = self._record(include_recording=True).model_dump(mode="json")
        revision["overview"] = "The committee heard an update on facilities reserves."
        revision["important_items"][-1].update(
            title=presentation,
            detail="Staff presented the projected facilities reserve balance.",
        )
        revision["citations"][-1]["supports"] = revision["important_items"][-1]["detail"]
        revision["evidence_basis"]["summary"] = "The agenda and recording support this coverage."
        revision["evidence_basis"]["limitations"] = ["Review covers the presentation excerpt."]
        revision["caveats"] = [unresolved_vote]
        act(self.copy_path, "revise", revision=PublicRecordContract.model_validate(revision))

        with self.subTest(stage="draft revision"):
            self.assertNotIn(presentation, get(meeting_url).get_text())
            search = get("/search", params={"q": presentation})
            self.assertIsNone(search.find("a", href=meeting_url))

        act(self.copy_path, "validate")
        approve_and_publish(self.copy_path)

        with self.subTest(stage="published revision"):
            page = get(meeting_url)
            search = get("/search", params={"q": presentation})
            self.assertIsNotNone(search.find("a", href=meeting_url))
            self.assertIn(agenda_url, [link.get("href") for link in page.select("header a")])
            notes = page.find("h2", string="Agenda notes")
            self.assertIsNotNone(notes)
            self.assertIn(agenda_note, notes.find_parent("section").get_text())
            updates_heading = page.find("h2", string="Meeting updates")
            self.assertIsNotNone(updates_heading)
            updates = updates_heading.find_parent("section")
            self.assertIn(presentation, updates.get_text())
            self.assertIn(unresolved_vote, updates.get_text())
            citation = updates.find("a", attrs={"data-citation-id": "recording-00-10"})
            self.assertIsNotNone(citation)
            self.assertIn("Recording 00:10", citation.get_text())

    def test_late_sqlite_errors_are_bounded_but_programming_errors_propagate(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        original = ReadOnlyDB.fetchall
        for table in ("public_record_versions", "public_sources"):
            for error in (sqlite3.OperationalError("synthetic schema error"), RuntimeError("bug")):

                def failing(db, sql, params=(), table=table, error=error):
                    if table in sql:
                        raise error
                    return original(db, sql, params)

                with self.subTest(table=table, error=type(error).__name__):
                    with mock.patch.object(ReadOnlyDB, "fetchall", failing):
                        if isinstance(error, sqlite3.Error):
                            self.assertEqual(
                                self._load_persisted(), (None, "persistent-schema-invalid")
                            )
                        else:
                            with self.assertRaises(RuntimeError):
                                self._load_persisted()

    def test_checksum_drift_rejects_existing_record_and_all_mutators(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        conn = sqlite3.connect(self.copy_path)
        try:
            conn.execute("UPDATE schema_migrations SET checksum=? WHERE version=2", ("0" * 64,))
            conn.commit()
        finally:
            conn.close()
        before = self.copy_path.read_bytes()
        self.assertEqual(self._load_persisted(), (None, "persistent-schema-invalid"))
        for operation in (
            apply_migrations,
            rollback_migrations,
            lambda path: persist_public_record(path, self._record(version=2)),
        ):
            with self.subTest(operation=operation):
                with self.assertRaises(RuntimeError):
                    operation(self.copy_path)
        self.assertEqual(before, self.copy_path.read_bytes())

    def test_http_import_graph_excludes_migration_execution(self) -> None:
        import subprocess
        import sys

        script = """
import importlib.abc
import sys
class DenyPipeline(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'pipeline' or fullname.startswith('pipeline.'):
            raise AssertionError('HTTP imported pipeline execution: ' + fullname)
sys.meta_path.insert(0, DenyPipeline())
import api.main
"""
        result = subprocess.run(
            [sys.executable, "-B", "-c", script], cwd=REPO_ROOT, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_apply_is_numbered_checksummed_and_idempotent(self) -> None:
        first = apply_migrations(self.copy_path)
        before_repeat = self.copy_path.read_bytes()
        second = apply_migrations(self.copy_path)

        self.assertEqual(first["applied"], [1, 2, 3])
        self.assertEqual(second["applied"], [])
        self.assertEqual(second["already_applied"], [1, 2, 3])
        self.assertEqual(before_repeat, self.copy_path.read_bytes())
        inspection = inspect_rehearsal(self.copy_path)
        self.assertEqual([row["version"] for row in inspection["applied_migrations"]], [1, 2, 3])
        self.assertTrue(all(len(row["checksum"]) == 64 for row in inspection["applied_migrations"]))
        self.assertTrue(inspection["private_unchanged"])

    def test_persisted_loader_selects_latest_published_version_and_route_is_read_only(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        persist_public_record(self.copy_path, self._record(version=2))

        approve_and_publish(self.copy_path)
        record, status = self._load_persisted()
        self.assertEqual(status, "persistent-ready")
        self.assertIn("version 2", record["headline"])

        original_path = settings.db_path
        settings.db_path = str(self.copy_path)
        before = self.copy_path.read_bytes()
        try:
            response = TestClient(app).get("/meetings/177")
        finally:
            settings.db_path = original_path
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Public-Record-Status"], "persistent-ready")
        self.assertIn("version 2", response.text)
        self.assertEqual(before, self.copy_path.read_bytes())

    def test_persisted_loader_selects_latest_eligible_version_when_newer_draft_exists(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        approve_and_publish(self.copy_path)
        draft_payload = self._record(version=3, include_recording=True).model_dump(mode="json")
        draft_payload["publication_state"] = "draft"
        persist_public_record(self.copy_path, PublicRecordContract.model_validate(draft_payload))
        record, status = self._load_persisted()
        self.assertEqual(status, "persistent-ready")
        self.assertNotIn("version 3", record["headline"])

    def _persist_untrusted_snapshot(self, payload):
        # Deliberate corruption fixture on the marked copy, bypassing operator authorization.
        from pipeline.public_record_migrations import (
            _persist_on_connection,
            _write_connection,
            assert_disposable_database,
        )

        path, marker = assert_disposable_database(self.copy_path)
        conn = _write_connection(path, marker["database_identity"])
        try:
            conn.execute("BEGIN IMMEDIATE")
            _persist_on_connection(conn, path, PublicRecordContract.model_validate(payload))
            conn.commit()
        finally:
            conn.close()

    def test_unaudited_superseded_history_is_invalid_even_with_valid_successor(self) -> None:
        apply_migrations(self.copy_path)
        payload = self._record().model_dump(mode="json")
        payload["publication_state"] = "superseded"
        self._persist_untrusted_snapshot(payload)
        persist_public_record(self.copy_path, self._record(version=2))
        self.assertEqual(self._load_persisted(), (None, "persistent-action-invalid"))

    def test_persisted_loader_rejects_changed_embedded_record_key(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        changed_payload = self._record(version=2).model_dump(mode="json")
        changed_payload["record_key"] = "plainville-school-committee:changed-embedded-key"
        changed = PublicRecordContract.model_validate(changed_payload)
        connection = sqlite3.connect(self.copy_path)
        try:
            connection.execute(
                """
                INSERT INTO public_record_versions
                    (public_meeting_id, record_key, version_number, contract_version,
                     content_json, content_sha256, source_set_sha256, evidence_basis,
                     publication_state, prepared_at, prepared_by, supersedes_version_id,
                     supersession_reason, created_at)
                SELECT public_meeting_id, record_key, 2, ?, ?, ?, source_set_sha256,
                       ?, ?, ?, ?, id, ?, created_at
                FROM public_record_versions WHERE version_number = 1
                """,
                (
                    changed.contract_version,
                    canonical_contract_json(changed),
                    contract_sha256(changed),
                    changed.evidence_basis.kind,
                    changed.publication_state,
                    changed.provenance.prepared_at.isoformat(),
                    changed.provenance.prepared_by,
                    changed.provenance.supersession_reason,
                ),
            )
            connection.commit()
        finally:
            connection.close()

        record, status = self._load_persisted()
        self.assertIsNone(record)
        self.assertEqual(status, "persistent-version-invalid")

    def test_persisted_loader_falls_back_only_when_public_schema_is_unavailable(self) -> None:
        record, status = self._load_persisted()
        self.assertIsNone(record)
        self.assertEqual(status, "persistent-storage-unavailable")

        apply_migrations(self.copy_path)
        record, status = self._load_persisted()
        self.assertIsNone(record)
        self.assertEqual(status, "persistent-record-missing")

    def test_persisted_loader_rejects_malformed_content_and_invalid_versions(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        connection = self._remove_version_update_trigger()
        try:
            connection.execute(
                "UPDATE public_record_versions SET content_json = ? WHERE version_number = 1",
                ("{}",),
            )
            connection.commit()
        finally:
            connection.close()
        self._restore_version_update_trigger()
        record, status = self._load_persisted()
        self.assertIsNone(record)
        self.assertEqual(status, "persistent-content-invalid")

    def test_persisted_loader_rejects_withdrawn_and_broken_version_chains(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        approve_and_publish(self.copy_path)
        act(
            self.copy_path,
            "withdraw",
            public_note="Synthetic withdrawal.",
            public_note_approved=True,
        )
        record, status = self._load_persisted()
        self.assertIsNone(record)
        self.assertEqual(status, "persistent-record-withdrawn")

        rollback_migrations(self.copy_path)
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        persist_public_record(self.copy_path, self._record(version=2))
        connection = self._remove_version_update_trigger()
        try:
            connection.execute(
                "UPDATE public_record_versions "
                "SET supersedes_version_id = id WHERE version_number = 2"
            )
            connection.commit()
        finally:
            connection.close()
        self._restore_version_update_trigger()
        record, status = self._load_persisted()
        self.assertIsNone(record)
        self.assertEqual(status, "persistent-chain-invalid")

    def test_persisted_loader_fails_closed_for_terminal_superseded_record(self) -> None:
        apply_migrations(self.copy_path)
        payload = self._record().model_dump(mode="json")
        payload["publication_state"] = "superseded"
        self._persist_untrusted_snapshot(payload)

        record, status = self._load_persisted()
        self.assertIsNone(record)
        self.assertEqual(status, "persistent-action-invalid")

    def test_checksum_drift_is_rejected(self) -> None:
        apply_migrations(self.copy_path)
        connection = sqlite3.connect(self.copy_path)
        connection.execute(
            "UPDATE schema_migrations SET checksum = ? WHERE version = 2", ("0" * 64,)
        )
        connection.commit()
        connection.close()

        with self.assertRaisesRegex(RuntimeError, "checksum or name mismatch"):
            apply_migrations(self.copy_path)

    def test_failed_numbered_migration_rolls_back_its_partial_ddl(self) -> None:
        migration_dir = self.temp_path / "broken-migrations"
        migration_dir.mkdir()
        for path in MIGRATIONS_DIR.iterdir():
            shutil.copy2(path, migration_dir / path.name)
        second_up = migration_dir / "0002_public_record_integrity.up.sql"
        second_up.write_text(
            "CREATE TABLE partial_table (id INTEGER);\nTHIS IS NOT SQL;\n",
            encoding="utf-8",
        )

        with mock.patch("pipeline.public_record_migrations.MIGRATIONS_DIR", migration_dir):
            with self.assertRaises(sqlite3.OperationalError):
                apply_migrations(self.copy_path)

        connection = self._read_only()
        try:
            versions = [
                row[0] for row in connection.execute("SELECT version FROM schema_migrations")
            ]
            partial = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='partial_table'"
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(versions, [1])
        self.assertIsNone(partial)

    def test_seed_preserves_source_linkage_and_is_idempotent(self) -> None:
        apply_migrations(self.copy_path)
        first = persist_public_record(self.copy_path, self._record())
        second = persist_public_record(self.copy_path, self._record())
        inspection = inspect_rehearsal(self.copy_path)

        self.assertTrue(first["inserted"])
        self.assertFalse(second["inserted"])
        self.assertEqual(first["record_version_id"], second["record_version_id"])
        self.assertEqual(inspection["public_table_counts"]["public_record_versions"], 1)
        self.assertEqual(inspection["public_table_counts"]["public_sources"], 1)
        self.assertTrue(inspection["private_unchanged"])

        connection = self._read_only()
        try:
            source = dict(
                connection.execute(
                    """
                    SELECT source_key, origin_type, origin_document_id, origin_video_id,
                           source_url, fingerprint_kind, fingerprint_sha256
                    FROM public_sources
                    """
                ).fetchone()
            )
            record_json = json.loads(
                connection.execute("SELECT content_json FROM public_record_versions").fetchone()[0]
            )
        finally:
            connection.close()
        expected_source = self._record().provenance.sources[0]
        self.assertEqual(source["source_key"], expected_source.source_key)
        self.assertEqual(source["origin_type"], "document")
        self.assertEqual(source["origin_document_id"], 177)
        self.assertIsNone(source["origin_video_id"])
        self.assertEqual(source["source_url"], expected_source.source_url)
        self.assertEqual(source["fingerprint_kind"], "content_sha256")
        self.assertEqual(source["fingerprint_sha256"], expected_source.fingerprint_sha256)
        self.assertEqual(
            {citation["source_key"] for citation in record_json["citations"]},
            {source["source_key"]},
        )

    def test_recording_source_links_to_video_origin_without_document_alias(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        persist_public_record(self.copy_path, self._record(version=2, include_recording=True))

        connection = self._read_only()
        try:
            sources = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT source_key, origin_type, origin_document_id, origin_video_id,
                           origin_recording_id, source_kind, fingerprint_kind,
                           fingerprint_sha256
                    FROM public_sources ORDER BY source_key
                    """
                )
            ]
        finally:
            connection.close()
        by_type = {source["origin_type"]: source for source in sources}
        self.assertEqual(set(by_type), {"document", "meeting_video"})
        self.assertEqual(by_type["document"]["origin_document_id"], 177)
        self.assertIsNone(by_type["document"]["origin_video_id"])
        self.assertEqual(by_type["meeting_video"]["origin_video_id"], 177)
        self.assertIsNone(by_type["meeting_video"]["origin_document_id"])
        self.assertIsNone(by_type["meeting_video"]["origin_recording_id"])
        self.assertEqual(by_type["meeting_video"]["source_kind"], "recording")
        self.assertEqual(by_type["meeting_video"]["fingerprint_kind"], "metadata_sha256")

    def test_recording_source_missing_origin_rolls_back_atomically(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())

        with self.assertRaisesRegex(RuntimeError, "meeting video origin is missing"):
            persist_public_record(
                self.copy_path,
                self._record(
                    version=2,
                    include_recording=True,
                    recording_origin_id=999,
                ),
            )

        connection = self._read_only()
        try:
            source_count = connection.execute("SELECT COUNT(*) FROM public_sources").fetchone()[0]
            version_count = connection.execute(
                "SELECT COUNT(*) FROM public_record_versions"
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(source_count, 1)
        self.assertEqual(version_count, 1)

    def test_source_origin_constraints_reject_mixed_or_missing_identifiers(self) -> None:
        apply_migrations(self.copy_path)
        connection = sqlite3.connect(self.copy_path)
        connection.execute("PRAGMA foreign_keys = ON")
        invalid_sql = """
            INSERT INTO public_sources
                (source_key, origin_type, origin_document_id, origin_video_id,
                 origin_recording_id, source_kind, title, source_url, fingerprint_kind,
                 fingerprint_sha256, retrieved_at, created_at)
            VALUES (?, 'meeting_video', ?, ?, NULL, 'recording', 'Invalid',
                    'https://videoplayer.telvue.com/invalid', 'metadata_sha256', ?, ?, ?)
        """
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    invalid_sql,
                    (
                        "mixed-origin",
                        177,
                        177,
                        "0" * 64,
                        "2026-09-05T00:00:00+00:00",
                        "2026-09-05T00:00:00+00:00",
                    ),
                )
            connection.rollback()
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    invalid_sql,
                    (
                        "missing-origin",
                        None,
                        999,
                        "0" * 64,
                        "2026-09-05T00:00:00+00:00",
                        "2026-09-05T00:00:00+00:00",
                    ),
                )
        finally:
            connection.close()

    def test_legacy_links_allow_split_and_many_legacy_reconciliation(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        connection = sqlite3.connect(self.copy_path)
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            public_body_id = connection.execute("SELECT id FROM public_bodies").fetchone()[0]
            original_public_meeting_id = connection.execute(
                "SELECT id FROM public_meetings WHERE meeting_key = ?",
                ("plainville-school-committee:2026-09-03:regular",),
            ).fetchone()[0]
            cursor = connection.execute(
                """
                INSERT INTO public_meetings
                    (meeting_key, public_body_id, meeting_date, session_label, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "plainville-school-committee:2026-09-03:executive",
                    public_body_id,
                    "2026-09-03",
                    "Executive Session",
                    "2026-09-05T00:00:00+00:00",
                ),
            )
            split_public_meeting_id = cursor.lastrowid
            connection.execute(
                """
                INSERT INTO public_meeting_legacy_links
                    (public_meeting_id, legacy_meeting_id, link_kind, linked_at)
                VALUES (?, 177, 'split', ?)
                """,
                (split_public_meeting_id, "2026-09-05T00:00:00+00:00"),
            )
            connection.execute(
                """
                INSERT INTO public_meeting_legacy_links
                    (public_meeting_id, legacy_meeting_id, link_kind, linked_at)
                VALUES (?, 178, 'ambiguous', ?)
                """,
                (original_public_meeting_id, "2026-09-05T00:00:00+00:00"),
            )
            connection.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO public_meeting_legacy_links
                        (public_meeting_id, legacy_meeting_id, link_kind, linked_at)
                    VALUES (?, 177, 'exact', ?)
                    """,
                    (original_public_meeting_id, "2026-09-05T00:00:00+00:00"),
                )
            connection.rollback()
            links = connection.execute(
                """
                SELECT public_meeting_id, legacy_meeting_id, link_kind
                FROM public_meeting_legacy_links
                ORDER BY public_meeting_id, legacy_meeting_id
                """
            ).fetchall()
        finally:
            connection.close()
        self.assertEqual(len(links), 3)
        self.assertEqual(sum(row[1] == 177 for row in links), 2)
        self.assertEqual(sum(row[0] == original_public_meeting_id for row in links), 2)

    def test_new_version_is_append_only_and_links_to_prior_version(self) -> None:
        apply_migrations(self.copy_path)
        first = persist_public_record(self.copy_path, self._record())
        second = persist_public_record(self.copy_path, self._record(version=2))

        connection = sqlite3.connect(self.copy_path)
        connection.row_factory = sqlite3.Row
        try:
            versions = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT id, version_number, supersedes_version_id, supersession_reason
                    FROM public_record_versions ORDER BY version_number
                    """
                )
            ]
            with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                connection.execute(
                    """
                    UPDATE public_record_versions
                    SET publication_state = 'published'
                    WHERE id = ?
                    """,
                    (first["record_version_id"],),
                )
            with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                connection.execute(
                    "DELETE FROM public_record_versions WHERE id = ?",
                    (first["record_version_id"],),
                )
        finally:
            connection.close()
        self.assertEqual(len(versions), 2)
        self.assertEqual(versions[1]["id"], second["record_version_id"])
        self.assertEqual(versions[1]["supersedes_version_id"], versions[0]["id"])
        self.assertEqual(versions[1]["supersession_reason"], "New official evidence reviewed.")

    def test_changed_record_key_is_rejected_atomically_for_new_version(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        payload = self._record(version=2).model_dump(mode="json")
        payload["record_key"] = "plainville-school-committee:changed-record-key"
        changed_identity = PublicRecordContract.model_validate(payload)

        with self.assertRaisesRegex(RuntimeError, "preserve predecessor.*record_key"):
            persist_public_record(self.copy_path, changed_identity)

        connection = sqlite3.connect(self.copy_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            versions = [
                tuple(row)
                for row in connection.execute(
                    """
                    SELECT record_key, version_number FROM public_record_versions
                    ORDER BY version_number
                    """
                )
            ]
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO public_record_versions
                        (public_meeting_id, record_key, version_number, contract_version,
                         content_json, content_sha256, source_set_sha256, evidence_basis,
                         publication_state, prepared_at, prepared_by, supersedes_version_id,
                         supersession_reason, created_at)
                    SELECT public_meeting_id, 'changed-record-key', 2, contract_version,
                           '{}', ?, source_set_sha256, evidence_basis, publication_state,
                           prepared_at, prepared_by, id, 'Invalid identity change', created_at
                    FROM public_record_versions WHERE version_number = 1
                    """,
                    ("f" * 64,),
                )
        finally:
            connection.close()
        self.assertEqual(versions, [("plainville-school-committee:2026-09-03:regular", 1)])

    def test_source_identity_or_fingerprint_mismatch_is_rejected_atomically(self) -> None:
        apply_migrations(self.copy_path)
        connection = sqlite3.connect(self.copy_path)
        connection.execute(
            "UPDATE documents SET source_url = 'https://example.test/wrong' WHERE id=177"
        )
        connection.commit()
        connection.close()

        with self.assertRaisesRegex(RuntimeError, "document source.*identity mismatch"):
            persist_public_record(self.copy_path, self._record())

        connection = self._read_only()
        try:
            counts = {
                table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in (
                    "public_bodies",
                    "public_meetings",
                    "public_sources",
                    "public_record_versions",
                )
            }
        finally:
            connection.close()
        self.assertEqual(set(counts.values()), {0})

    def test_rollback_removes_public_schema_and_restores_exact_private_baseline(self) -> None:
        apply_migrations(self.copy_path)
        persist_public_record(self.copy_path, self._record())
        persist_public_record(self.copy_path, self._record(version=2))
        result = rollback_migrations(self.copy_path)
        inspection = inspect_rehearsal(self.copy_path)

        self.assertEqual(result["rolled_back"], [3, 2, 1])
        self.assertEqual(inspection["applied_migrations"], [])
        self.assertEqual(inspection["public_table_counts"], {})
        self.assertTrue(inspection["private_unchanged"])
        self.assertEqual(
            inspection["baseline_private_snapshot"], inspection["current_private_snapshot"]
        )

    def test_mutations_refuse_live_and_unmarked_database_paths(self) -> None:
        with self.assertRaisesRegex(RehearsalSafetyError, "refusing live database path"):
            apply_migrations(REPO_ROOT / "plainville.db")
        unmarked = self.temp_path / "unmarked.db"
        unmarked.write_bytes(self.source_path.read_bytes())
        with self.assertRaisesRegex(RehearsalSafetyError, "marker"):
            apply_migrations(unmarked)
        self.assertFalse(marker_path(unmarked).exists())

    def test_marker_is_bound_to_file_identity_and_replacement_is_refused(self) -> None:
        marker = json.loads(marker_path(self.copy_path).read_text(encoding="utf-8"))
        self.assertEqual(marker["database_identity"], filesystem_identity(self.copy_path))
        original = self.temp_path / "original-marked-copy.db"
        self.copy_path.replace(original)
        shutil.copy2(self.source_path, self.copy_path)

        with self.assertRaisesRegex(RehearsalSafetyError, "filesystem identity changed"):
            apply_migrations(self.copy_path)

    def test_hard_linked_disposable_database_is_refused(self) -> None:
        alias = self.temp_path / "phase2-copy-hardlink.db"
        try:
            os.link(self.copy_path, alias)
        except OSError as error:
            self.skipTest(f"filesystem does not support test hard links: {error}")

        with self.assertRaisesRegex(RehearsalSafetyError, "hard links"):
            apply_migrations(self.copy_path)

    def test_public_http_request_cannot_invoke_migrations(self) -> None:
        original_path = settings.db_path
        settings.db_path = str(self.copy_path)
        fixture_hash = hashlib.sha256(self.fixture_content.encode("utf-8")).hexdigest()
        try:
            with (
                mock.patch("api.public_records.EXPECTED_AGENDA_CONTENT_SHA256", fixture_hash),
                mock.patch(
                    "pipeline.public_record_migrations.apply_migrations",
                    side_effect=AssertionError("HTTP attempted migration"),
                ) as migrate,
            ):
                response = TestClient(app).get("/meetings/177")
        finally:
            settings.db_path = original_path

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["X-Public-Record-Status"], "persistent-storage-unavailable"
        )
        migrate.assert_not_called()
        connection = self._read_only()
        try:
            migration_table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNone(migration_table)


if __name__ == "__main__":
    unittest.main()
