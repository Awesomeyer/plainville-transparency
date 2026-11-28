# ADR 003: Public Meeting Record MVP

Status: accepted for local public-record rehearsal, including September 7 review/publication policy

Date: 2026-09-05

## Context

Plainville Transparency has a working private pipeline: source checks, document ingestion,
Gemini document summaries, a daily once-only digest, KP Policy Subcommittee alerts, video
discovery, and bounded private KP Early Reads. The existing public site lists bodies,
meetings, documents, and one preferred document summary. It does not yet provide a
meeting-level record with claim-level source references or explicit evidence limits.

Local Record was reviewed as a product and visual reference. Relevant patterns are:

- state the AI and source caveat before the record;
- make the official source and review state easy to find;
- organize records around a clear headline, short overview, extracted items, and topics;
- keep evidence limitations beside decisions, votes, and actions;
- link a corrections path from every record;
- use a calm editorial hierarchy that makes long civic records scannable.

Plainville Transparency will not copy Local Record branding, publication numbering,
geographic edition model, alert solicitation, place network, or vote-search features.

## Decision

Build a separate, source-backed public meeting-record layer. Preserve the existing private
pipeline and its tables, flags, scheduler, delivery behavior, and ignored Early Read
artifacts.

Public HTTP requests are query-only. They may read existing official-source metadata and a
previously prepared public record. They must not initialize or migrate a database, ingest a
source, call a content or model service, generate a record, send a message, or change state.
Markdown-derived HTML is sanitized after rendering with an explicit element and attribute
allowlist. Link targets in Markdown must use HTTP or HTTPS. Stored official-source links
must additionally match the approved source-host allowlist; invalid links are omitted.

Public records use evidence-specific language:

- an agenda establishes scheduled business only;
- a past meeting date does not establish that an agenda item occurred;
- decisions, votes, and actions appear only when an official post-meeting source supports
  them;
- missing evidence is displayed as a limitation, not converted into a factual claim;
- every important item cites a source locator;
- Early Reads remain private and cannot be used as public evidence.

The first vertical slice is the Plainville School Committee meeting dated September 3,
2026, using existing meeting and document ID 177. The record is an in-code, fixture-like
prototype tied to the identity, exact source URL, and SHA-256 content fingerprint of that
official agenda row. A mismatch suppresses the static record and any legacy summary while
leaving the official document listing available. The response exposes a bounded diagnostic
status for verification. The record is not persisted to the live database and is not
derived at request time.

## Public MVP data model direction

The later persistent layer should add versioned, additive public tables rather than change
private pipeline rows:

- `public_bodies`: stable public slugs and descriptions mapped to existing body keys;
- `public_meetings`: stable meeting identity, including multiple sessions on one date;
- `public_meeting_legacy_links`: many-to-many reconciliation from current meeting rows, with
  exact-pair uniqueness and exact, split, or ambiguous link states;
- `public_sources` and `public_meeting_sources`: official documents or recordings plus
  section, page, or timestamp locators and meeting matching state;
- `public_record_versions`: immutable validated content, citations, evidence basis,
  publication state, provenance, and supersession reason;
- `topics` and `public_record_topics`: controlled public navigation terms;
- `schema_migrations`: numbered, checksummed migration evidence.

Structured public content should include headline, overview, important items, decisions,
votes, actions, topics, caveats, citations, AI disclosure, and source completeness. Claims
must retain source identifiers and locators. New official evidence creates a new version;
generation failure leaves the last valid explicitly published version available.

## Phase 2 contract and migration decision

Public-record contract version `1.0.0` is a strict Pydantic model with unknown fields rejected.
It includes stable meeting and record keys, an integer record version, every content section
above, evidence basis, per-source completeness, AI disclosure, reviewed provenance, and one
publication state. Claim citations must resolve to immutable provenance sources. Available
evidence must name a source. An agenda-only record cannot establish decisions, votes, or
actions. Canonical sorted JSON provides the immutable record content SHA-256.

Each provenance source has a discriminated origin: `document`, `meeting_video`, or
`meeting_recording`. Document origins carry only a document ID, a document source kind, and a
content fingerprint. Video and recording origins carry only their matching private row ID, the
recording source kind, and a stable metadata fingerprint. SQLite check constraints and foreign
keys reject mixed, missing, or nonexistent origin combinations.

Two numbered migrations implement the approved tables. Each migration checksum covers both
its up and down SQL and is recorded in `schema_migrations`. Each number runs in its own SQLite
transaction. The second migration adds indexes and write-blocking triggers for source rows and
record versions. Corrections require a new source identity or record version; version rows are
never updated or deleted during normal operation. A composite self-reference requires a new
version to preserve both its predecessor's public meeting and record key.

Phase 2 tooling is rehearsal-only. It refuses the live `plainville.db`, refuses the configured
API database path, and requires a sidecar marker created along with a read-only SQLite backup.
The marker stores a deterministic private-data baseline and the created file's filesystem
identity. Mutation rechecks that identity, rejects replacement files, rejects hard links, and
also uses filesystem same-file checks against known live paths. Apply, record persistence,
inspection, repeat application, rollback, and reapplication operate only on that marked copy.
No migration entry point is imported by the HTTP application.

## Phase 2 acceptance criteria

- Contract `1.0.0` validates all approved content, evidence, disclosure, provenance, citation,
  completeness, topic, and publication fields.
- Document, video, and recording origins cannot be confused or multiply populated.
- Source identifiers, URLs, fingerprints, and legacy meeting linkage are preserved.
- Legacy reconciliation supports one legacy row split across public meetings and one public
  meeting supported by multiple legacy rows while preserving exact-pair uniqueness.
- Immutable content creates append-only record versions with explicit supersession linkage.
- Every new version preserves its predecessor's public meeting and record key.
- Numbered migration application is transactional, checksum-verified, and idempotent.
- Rollback removes the public schema and leaves every private row and delivery flag unchanged.
- The meeting 177 record persists only to a marked disposable database copy.
- Marked database replacement and hard-link aliases fail closed before mutation.
- Public HTTP requests remain read-only and cannot invoke migrations.
- Focused and full automated verification passes without a live DB write or external call.

## Phase 1 acceptance criteria

- `/meetings/177` renders a clear agenda-based public record.
- The page never implies that scheduled votes, decisions, or actions occurred.
- Important items cite the official agenda and its sections.
- Agenda, packet, minutes, and recording completeness are displayed separately.
- The AI-assisted nature and authoritative-source caveat are prominent.
- A corrections path is available from the record and global navigation.
- The public database connection uses SQLite read-only and query-only protections.
- Markdown output is sanitized after rendering, and unsafe links and images are removed.
- Stored source links render only when they pass the HTTP(S) and approved-host policy.
- The prototype renders only while its exact agenda identity and content fingerprint match.
- A source mismatch fails closed and exposes a testable diagnostic state.
- Route handling performs no network, ingestion, summarization, migration, or write work.
- Existing private pipeline implementation and scheduling behavior are unchanged.
- Automated tests and desktop/mobile visual checks pass.

## Deferred decisions

- the corrections email address before launch (email/manual triage is settled);
- source matching policy when several meetings share a date or a recording title is
  ambiguous;
- public deployment architecture and sanitized database export.

## Approval gates

Require a new approval before a live database migration, source retrieval, model/API call,
backfill, automatic public refresh, scheduler change, email or alert change, publication,
deployment, Git commit, or remote configuration.

The 2026-09-05 ADR 002 amendment remains the authority for private KP Early Reads. Public
Early Reads remain outside the approved boundary.

## September 7 review/publication amendment

The [accepted policy](public-record-review-publication-policy.md) supersedes every earlier
validated-version eligibility rule and automatic prototype fallback in this ADR. The
[evidence-basis acceptance](verification-public-record-evidence-basis-acceptance-2026-09-06.md)
closed the prior structural correction; it did not approve any real record for publication.

Structural validation, named human approval and publication are distinct. Draft/validated/
approved candidates stay private. Migration 3 adds an immutable, hash-linked action journal;
the local operator appends action evidence and state snapshots atomically. Publication
requires exact candidate/source approval and retains all editorial fields while recording
both canonical hashes. See the [implementation specification](public-record-workflow-spec.md)
and [operator guide](public-record-operator-guide.md).

The public loader replays valid publication/withdrawal evidence after validating the entire
chain. A valid later draft preserves a publication and never reverses withdrawal. Invalid
later data suppresses generated content. Search uses the same loader; home/body listings
contain official metadata only. Legacy summaries are removed from rendering and matching.
Only approved public notes/dates are exposed in history; obsolete content remains private.
The first two migrations and the editorial contract stay unchanged.

Production schema absence is metadata-only. The meeting 177 demo requires both explicit
local environment and demo flags. Corrections email is configurable and pending Greg's
address. The operator remains disposable-only and trusts local human attestation; no live
migration, deployment, real factual approval or publication is authorized by this amendment.

## September 13 before/after lifecycle amendment

Greg selected both the pre-meeting and post-meeting views as equally valuable. A public meeting
record is therefore one stable page with two source-aware phases, not two competing products:

- **Before the meeting — What was scheduled:** items supported only by an official agenda or
  packet, with their original citations.
- **After the meeting — What happened:** decisions, votes and actions supported by minutes or
  recordings, plus important context that depends on post-meeting evidence.

Both phases remain visible on the same page. Agenda-only records show the after phase as awaiting
official post-meeting evidence. Merely finding minutes or a recording does not mark outcomes as
established; at least one validated outcome section must establish or partially establish a claim.
Items with any minutes or recording dependency do not appear in the before phase.

This is a presentation and product-direction amendment. It does not change the contract,
publication eligibility, human-review authority, source validation, search visibility, or any
live-data boundary. The first implementation remains synthetic/disposable-only and requires an
independent acceptance review before further product expansion.

## November 15 meeting-page layout amendment

Greg chose one meeting page that adds information as evidence becomes available. Keep the
official agenda in the header. Show **Meeting updates** when a published version contains
recording- or minutes-cited coverage or documented outcomes. Place **Agenda notes** below
updates when agenda- or packet-only notes are available. Keep material gaps with the coverage.
The same meeting URL and search both use the existing eligible published version. Automatic
public publication remains a separate policy decision.
