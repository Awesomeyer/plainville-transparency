# Public Meeting Record Contract 1.0.0

Date: 2026-09-05

## Contract

`api/public_record_contract.py` is the executable contract. It uses strict frozen Pydantic
models, rejects unknown fields, and can emit JSON Schema. `public_records/meeting-177-v1.json`
is the first reviewed instance.

The top-level fields are:

- `contract_version`, `record_key`, and append-only `record_version`;
- stable public/private meeting identity and legacy meeting linkage;
- `headline`, `overview`, `important_items`, `decisions`, `votes`, and `actions`;
- controlled `topics`, explicit `caveats`, and claim-level `citations`;
- `evidence_basis` and separate agenda/packet/minutes/recording `completeness`;
- `ai_disclosure`, reviewed `provenance`, and `publication_state`.

Every citation resolves to one provenance source and is consumed by at least one structured
claim. Provenance uses a discriminated `document`, `meeting_video`, or `meeting_recording`
origin. A document origin carries only its document ID and content SHA-256; video and recording
origins carry only their corresponding private-row ID and a stable metadata SHA-256. Source
kind, fingerprint kind, and origin type must agree. Every available completeness category names
a provenance source. Official-source URLs must pass the same approved-host policy used by the
public renderer. Fingerprints are lowercase SHA-256 values. Agenda-only records cannot
establish decisions, votes, or actions.

Evidence labels are checked against the distinct source kinds named by
`evidence_basis.source_keys`; `mixed` requires at least two kinds. Every source cited by an
important item, decision, vote, or action must be included in that declared basis. Omitted
claim-source keys cause a validation error that identifies the missing keys. Sources listed
only for completeness may remain outside the basis and do not automatically change its kind.
Each established or partially established decision, vote, or action item must cite at least
one official minutes or recording source. Agenda and packet citations may supplement that evidence but cannot
establish an outcome alone. Completeness categories must reference their matching source
kinds, and meeting dates must be real calendar dates. These checks establish structural
evidence eligibility only: human review must still determine whether the cited source
actually supports each claim.

The shared public view renders citation IDs, source keys, locators, support descriptions,
structured outcome items, completeness notes, and every provenance source. Source anchors
encode each exact source key as hexadecimal UTF-8, preserving distinct keys without HTML
identifier collisions. Public-source row IDs are labeled as public source IDs. Meeting 177
uses this same renderer and the packaged reviewed contract after its existing private agenda
identity and content-fingerprint gate passes.

## Read-only schema compatibility

`api/public_schema.py` is the shared compatibility definition for persistence, public loading,
and migration rehearsal checks. It reads the packaged up/down SQL to calculate checksums;
it never executes SQL migrations. HTTP imports are tested with all pipeline imports blocked.

Persistence and loading require the exact complete ordered migration list, including each
version, name, and checksum. Missing, duplicate, renamed, unknown, and drifted entries fail
closed. Required table, index, and trigger definitions are compared against the packaged
CREATE statements, including columns, constraints, keys, and trigger bodies. The comparison
normalizes whitespace runs outside string literals and a terminal semicolon. Equivalent
hand-built schemas with different DDL are intentionally not supported by this bounded policy.
Apply/rollback alone may accept an intact leading migration prefix to preserve transactional
recovery; a missing migration entry with leftover objects is not an intact prefix.

Only absence of all known or public-namespaced schema objects, together with explicit
local environment and demo flags, permits the fingerprint-gated prototype. Production
storage absence exposes official metadata only. Object-name detection follows SQLite's case-insensitive identifier behavior.
Malformed, partial, unreadable, or incompatible storage returns `persistent-schema-invalid`,
suppresses generated records, and does not activate the prototype. Expected SQLite
errors from later public-record queries use the same bounded status. Unexpected programming
errors propagate. The September 7 publication policy below governs eligibility.

The canonical record encoding is UTF-8 JSON with keys sorted and compact separators. Its
SHA-256 is the immutable record-version fingerprint. A second version must name version 1 as
its predecessor and provide a supersession reason.

## Disposable-only rehearsal

The CLI at `pipeline.public_record_migrations` is intentionally separate from the API and
scheduler. Mutating commands accept only a database that:

1. is not the repository live DB or configured API DB;
2. was created by the CLI's read-only SQLite backup command; and
3. still has the matching `.phase2-disposable.json` sidecar marker;
4. is the same filesystem object recorded in that marker; and
5. has exactly one filesystem link.

Run from the repository root against a separately created synthetic source fixture.
For a complete synthetic setup use the [operator rehearsal](public-record-operator-guide.md).
Do not open the live database for this slice:

```powershell
uv run python -B -m pipeline.public_record_migrations create-copy `
  --source tmp\synthetic-private-source.db --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations apply --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations inspect --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations apply --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations seed-meeting-177 `
  --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations inspect --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations rollback --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations inspect --db tmp\phase2-rehearsal.db
```

Repeated `apply` and meeting 177 persistence are no-ops when their checksums match. A changed
migration checksum or changed content under an existing version number fails closed. Rollback
runs versions in reverse order and transactionally removes all public tables. Inspection opens
the copy read-only and compares private-table counts, full-row fingerprints, delivery flags,
and recording states with the copy-time baseline.

`public_meeting_legacy_links` is deliberately many-to-many. Each exact public/legacy pair is
unique, while one legacy meeting may be split into several public sessions and one public
meeting may reconcile several legacy rows. Link state records `exact`, `split`, or `ambiguous`.

Record versions use a composite predecessor foreign key over predecessor ID, public meeting,
and record key. Persistence checks the same identity before insert, so changing a record key or
meeting during supersession rolls back the entire attempt.

## Human review and public eligibility (September 7)

Contract version 1.0.0 validates structure, not factual support or permission to publish.
The provenance `review_status` is descriptive and confers no authority. Prior references
to validated records being public are superseded by the
[accepted policy](public-record-review-publication-policy.md).

Migration 3 stores strict `ActionEvidence` payloads (`api/public_record_actions.py`) with
request identity, actor, UTC timestamp, candidate/result IDs and hashes, source-set hash,
previous action hash, decision, private review material and separately approved public note.
The candidate ID/hash identifies the expected latest predecessor. Result version numbers
resolve through the immutable version table. Approval includes individual source fingerprints,
reviewed URL/locators/date and all four factual-review checklist items. The journal and
snapshot/source rows reject updates and deletes. Shared schema validation covers all three
migration checksums and required DDL; no HTTP migration code is imported.

The operator creates a new snapshot for every content/state transition. Approval appends
only an event. Publication preserves the complete candidate except `record_version`,
`publication_state`, `provenance.supersedes_record_version`, and
`provenance.supersession_reason`; both canonical hashes are retained. Submitted JSON
publication/approval labels cannot bypass the operator gate.

Public eligibility requires a published snapshot with valid approval and publication action
evidence. Replay verifies the whole content/source/version/action chain first. An effective
withdrawal survives later drafts. Restoration requires a new candidate, approval and explicit
restoration action. Invalid chains fail closed before selection. Raw private draft/validated
imports remain readable for compatibility but never become public without explicit actions.

Source-fingerprint and identity checks still run at approval/publication. Withdrawal copies
only already verified immutable source evidence so mutable private-source drift cannot block
suppression. Public history exposes approved dates/notes only; private audit payloads have
no public route. See the [operator guide](public-record-operator-guide.md) for commands,
trust boundaries, configuration and remaining release prerequisites.
