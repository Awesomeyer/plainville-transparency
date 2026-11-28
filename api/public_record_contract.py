"""Versioned validation contract for persistent public meeting records."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from api.rendering import safe_source_url

CONTRACT_VERSION = "1.0.0"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class MeetingIdentity(ContractModel):
    meeting_key: str = Field(min_length=1)
    public_body_slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    private_body_key: str = Field(min_length=1)
    body_name: str = Field(min_length=1)
    meeting_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    session_label: str = Field(min_length=1)
    legacy_meeting_id: int = Field(gt=0)

    @field_validator("meeting_date")
    @classmethod
    def require_calendar_date(cls, value: str) -> str:
        date.fromisoformat(value)
        return value


class Citation(ContractModel):
    citation_id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    source_key: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    supports: str = Field(min_length=1)


class ImportantItem(ContractModel):
    title: str = Field(min_length=1)
    detail: str = Field(min_length=1)
    citation_ids: tuple[str, ...] = Field(min_length=1)


class OutcomeItem(ContractModel):
    statement: str = Field(min_length=1)
    citation_ids: tuple[str, ...] = Field(min_length=1)


class OutcomeSection(ContractModel):
    status: Literal["established", "partially_established", "not_established"]
    summary: str = Field(min_length=1)
    items: tuple[OutcomeItem, ...] = ()

    @model_validator(mode="after")
    def require_evidence_for_established_outcomes(self) -> OutcomeSection:
        if self.status != "not_established" and not self.items:
            raise ValueError("established outcome sections require at least one cited item")
        if self.status == "not_established" and self.items:
            raise ValueError("not-established outcome sections cannot contain factual items")
        return self


class Topic(ContractModel):
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    label: str = Field(min_length=1)


class EvidenceBasis(ContractModel):
    kind: Literal["agenda", "packet", "minutes", "recording", "mixed"]
    summary: str = Field(min_length=1)
    source_keys: tuple[str, ...] = Field(min_length=1)
    limitations: tuple[str, ...] = Field(min_length=1)


class CompletenessEntry(ContractModel):
    status: Literal["available", "not_separately_identified", "not_found", "not_reviewed"]
    source_keys: tuple[str, ...] = ()
    note: str = Field(min_length=1)

    @model_validator(mode="after")
    def available_entries_reference_sources(self) -> CompletenessEntry:
        if self.status == "available" and not self.source_keys:
            raise ValueError("available evidence must identify at least one source")
        if self.status != "available" and self.source_keys:
            raise ValueError("unavailable evidence cannot identify a source")
        return self


class SourceCompleteness(ContractModel):
    agenda: CompletenessEntry
    packet: CompletenessEntry
    minutes: CompletenessEntry
    recording: CompletenessEntry


class AIDisclosure(ContractModel):
    assisted: bool
    label: str = Field(min_length=1)
    note: str = Field(min_length=1)
    authoritative_source_required: bool


class DocumentOrigin(ContractModel):
    origin_type: Literal["document"]
    document_id: int = Field(gt=0)


class MeetingVideoOrigin(ContractModel):
    origin_type: Literal["meeting_video"]
    meeting_video_id: int = Field(gt=0)


class MeetingRecordingOrigin(ContractModel):
    origin_type: Literal["meeting_recording"]
    meeting_recording_id: int = Field(gt=0)


type SourceOrigin = Annotated[
    DocumentOrigin | MeetingVideoOrigin | MeetingRecordingOrigin,
    Field(discriminator="origin_type"),
]


class ProvenanceSource(ContractModel):
    source_key: str = Field(min_length=1)
    origin: SourceOrigin
    source_kind: Literal["agenda", "packet", "minutes", "recording"]
    title: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    fingerprint_kind: Literal["content_sha256", "metadata_sha256"]
    fingerprint_sha256: str
    retrieved_at: datetime

    @field_validator("source_url")
    @classmethod
    def require_approved_official_url(cls, value: str) -> str:
        if safe_source_url(value) is None:
            raise ValueError("source_url must be an approved official HTTP(S) URL")
        return value

    @field_validator("fingerprint_sha256")
    @classmethod
    def require_sha256(cls, value: str) -> str:
        if not _SHA256_RE.fullmatch(value):
            raise ValueError("fingerprint_sha256 must be 64 lowercase hexadecimal characters")
        return value

    @model_validator(mode="after")
    def require_origin_compatible_source_and_fingerprint(self) -> ProvenanceSource:
        is_document = self.origin.origin_type == "document"
        if is_document:
            if self.source_kind == "recording" or self.fingerprint_kind != "content_sha256":
                raise ValueError(
                    "document origins require a document source kind and content fingerprint"
                )
        elif self.source_kind != "recording" or self.fingerprint_kind != "metadata_sha256":
            raise ValueError(
                "video and recording origins require recording kind and metadata fingerprint"
            )
        return self


class Provenance(ContractModel):
    prepared_at: datetime
    prepared_by: str = Field(min_length=1)
    review_status: Literal["unreviewed", "reviewed", "approved"]
    sources: tuple[ProvenanceSource, ...] = Field(min_length=1)
    supersedes_record_version: int | None = Field(default=None, gt=0)
    supersession_reason: str | None = None

    @model_validator(mode="after")
    def validate_supersession_pair(self) -> Provenance:
        if (self.supersedes_record_version is None) != (self.supersession_reason is None):
            raise ValueError("superseded version and reason must be provided together")
        return self


class PublicRecordContract(ContractModel):
    contract_version: Literal[CONTRACT_VERSION]
    record_key: str = Field(min_length=1)
    record_version: int = Field(gt=0)
    meeting: MeetingIdentity
    headline: str = Field(min_length=1)
    overview: str = Field(min_length=1)
    important_items: tuple[ImportantItem, ...]
    decisions: OutcomeSection
    votes: OutcomeSection
    actions: OutcomeSection
    topics: tuple[Topic, ...]
    caveats: tuple[str, ...] = Field(min_length=1)
    citations: tuple[Citation, ...] = Field(min_length=1)
    evidence_basis: EvidenceBasis
    completeness: SourceCompleteness
    ai_disclosure: AIDisclosure
    provenance: Provenance
    publication_state: Literal["draft", "validated", "published", "superseded", "withdrawn"]

    @model_validator(mode="after")
    def validate_references_and_evidence_boundary(self) -> PublicRecordContract:
        citation_ids = [citation.citation_id for citation in self.citations]
        if len(citation_ids) != len(set(citation_ids)):
            raise ValueError("citation_id values must be unique")

        source_keys = [source.source_key for source in self.provenance.sources]
        if len(source_keys) != len(set(source_keys)):
            raise ValueError("provenance source_key values must be unique")
        known_sources = set(source_keys)
        if any(citation.source_key not in known_sources for citation in self.citations):
            raise ValueError("every citation source_key must resolve to provenance")

        known_citations = set(citation_ids)
        referenced_citations = {
            citation_id for item in self.important_items for citation_id in item.citation_ids
        }
        for section in (self.decisions, self.votes, self.actions):
            referenced_citations.update(
                citation_id for item in section.items for citation_id in item.citation_ids
            )
        if not referenced_citations <= known_citations:
            raise ValueError("claim citation_ids must resolve to citations")
        if known_citations != referenced_citations:
            raise ValueError("every citation must support at least one structured claim")

        if not set(self.evidence_basis.source_keys) <= known_sources:
            raise ValueError("evidence_basis source_keys must resolve to provenance")
        claim_sources = {
            citation.source_key
            for citation in self.citations
            if citation.citation_id in referenced_citations
        }
        missing_basis_sources = claim_sources - set(self.evidence_basis.source_keys)
        if missing_basis_sources:
            raise ValueError(
                "evidence_basis.source_keys must include every claim-cited source; "
                f"missing: {', '.join(sorted(missing_basis_sources))}"
            )
        completeness_sources = {
            key
            for entry in (
                self.completeness.agenda,
                self.completeness.packet,
                self.completeness.minutes,
                self.completeness.recording,
            )
            for key in entry.source_keys
        }
        if not completeness_sources <= known_sources:
            raise ValueError("completeness source_keys must resolve to provenance")

        topic_slugs = [topic.slug for topic in self.topics]
        if len(topic_slugs) != len(set(topic_slugs)):
            raise ValueError("topic slugs must be unique")

        if self.record_version == 1 and self.provenance.supersedes_record_version is not None:
            raise ValueError("record version 1 cannot supersede another version")
        if self.record_version > 1:
            if self.provenance.supersedes_record_version != self.record_version - 1:
                raise ValueError(
                    "a new record version must supersede the immediately prior version"
                )

        sources = {source.source_key: source for source in self.provenance.sources}
        basis_kinds = {sources[key].source_kind for key in self.evidence_basis.source_keys}
        expected_kind = next(iter(basis_kinds)) if len(basis_kinds) == 1 else "mixed"
        if self.evidence_basis.kind != expected_kind:
            raise ValueError("evidence_basis kind must match distinct referenced source kinds")
        for kind in ("agenda", "packet", "minutes", "recording"):
            if any(
                sources[key].source_kind != kind
                for key in getattr(self.completeness, kind).source_keys
            ):
                raise ValueError("completeness sources must match their source kind")

        citations = {citation.citation_id: citation for citation in self.citations}
        for section in (self.decisions, self.votes, self.actions):
            for item in section.items:
                if not any(
                    sources[citations[key].source_key].source_kind in {"minutes", "recording"}
                    for key in item.citation_ids
                ):
                    raise ValueError(
                        "agenda-only records cannot establish outcomes; every outcome item "
                        "requires an official minutes or recording citation"
                    )
        return self


def canonical_contract_json(record: PublicRecordContract) -> str:
    """Return stable JSON used for content-addressed immutable versions."""
    return json.dumps(
        record.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def contract_sha256(record: PublicRecordContract) -> str:
    return hashlib.sha256(canonical_contract_json(record).encode("utf-8")).hexdigest()


def load_public_record_contract(path: str) -> PublicRecordContract:
    with open(path, encoding="utf-8") as handle:
        return PublicRecordContract.model_validate_json(handle.read())
