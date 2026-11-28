# Disposable local operator workflow

The [accepted policy](public-record-review-publication-policy.md) distinguishes structural
validation, human approval, and explicit publication. The current CLI is rehearsal-only:
every database access requires the existing filesystem-bound disposable marker and refuses
both the repository live database and the configured API database. Do not point it at
`plainville.db`. There is no HTTP administration or background operator job.

## Repeat the synthetic demonstration

From the repository root, use a **new** output directory:

```powershell
.\.venv\Scripts\python.exe -B -m tests.rehearse_public_record_workflow `
  --output tmp\publication-workflow-new-rehearsal
```

This creates synthetic private tables, a marked disposable copy, applies migrations 1–3,
and exercises the actual CLI with explicitly simulated preparer/reviewer/publisher actors.
It writes the draft, review packet, every action request, immutable event results, HTML
for nine lifecycle states, and `proof.json`. It asserts unchanged private rows and unchanged
database bytes across HTTP reads. No official URLs are fetched and no email is sent.
Its simulated approvals are test evidence only; they are never Greg's factual review.

## Explicit operator commands

On a separately prepared, migrated, marked disposable database:

```powershell
.\.venv\Scripts\python.exe -B -m pipeline.public_record_workflow `
  --db tmp\operator-disposable.db prepare draft.json `
  --request-id preparation-001 --reason "Initial candidate preparation"
.\.venv\Scripts\python.exe -B -m pipeline.public_record_workflow `
  --db tmp\operator-disposable.db packet 177
.\.venv\Scripts\python.exe -B -m pipeline.public_record_workflow `
  --db tmp\operator-disposable.db action action-request.json
```

`prepare` requires an initial `draft` with identified `provenance.prepared_by`. It appends
the snapshot and preparation event in one transaction. Use `revise` for later candidates.
Raw migration imports remain restricted to private draft/validated snapshots for existing
rehearsals; they cannot authorize public state.

Every action request uses the `candidate_version_id` and `candidate_sha256` from a fresh
packet. The candidate is also the expected current predecessor. A basic validation request:

```json
{
  "request_id": "validation-001",
  "action": "validate",
  "actor": "Identified preparer",
  "candidate_version_id": 1,
  "candidate_sha256": "COPY_THE_EXACT_64_CHARACTER_HASH_FROM_THE_PACKET",
  "reason": "Candidate ready for structural checks"
}
```

The illustrative placeholder is intentionally invalid. Replace it with the exact packet
hash. Do not use template examples to attest that review occurred.

| Action | Operator input and effect |
| --- | --- |
| `revise` | Reason; optional complete `revision` contract. Append a private draft. |
| `correct` | Prior publication, reason, optional complete revision. Current publication remains. |
| `validate` | Current draft. Recheck contract, chain, schema, linkage and private source fingerprints; append validated snapshot. |
| `request_changes` | Named human, `human_attested: true`, specific issues in `reason`; optional revision. Append draft and require fresh review. |
| `approve` | Current validated candidate, human attestation, completed checklist and source observations. Append approval event only. |
| `publish` | Separate named human action on that exact approved candidate. Append published snapshot. Replacements require an approved public note. |
| `withdraw` | Named human, private reason, approved public note. Append withdrawal and suppress generated text. |
| `restore` | After withdrawal, revise/validate/approve a new candidate first. Separate human restoration action and approved public note append a new publication. |

For approval, set every returned checklist item to `true` only after actual review:
`identity`, `narrative_and_claims`, `locators_and_certainty`, `limits_and_disclosure`.
Copy `reviewed_sources_template` to `reviewed_sources`, recording each reviewed URL,
fingerprint, locator and actual ISO review date. Completeness-only sources are included
in this identity review without changing the record's evidence classification. Private
review notes go in `review_notes`; the specific decision/reason goes in `reason`.

The packet includes the entire candidate, immediate-predecessor diff, evidence basis,
sources and claim/citation mapping. Check headline and overview as well as structured
claims. A recording metadata hash is not a media-byte fingerprint or proof of watching.
Agents may prepare/check material but must never submit human attestations for real records.
Greg is the designated initial reviewer/publisher under the accepted policy.

Public notes use `public_note` plus explicit `public_note_approved: true` and human
attestation. Write concise suitable notes without private reviewer or submitter details,
or restating removed claims. Only dates and approved public notes reach public history.

Identical repeated request IDs return the recorded result without adding rows. Conflicting
reuse and stale candidates fail. Publication records both candidate and result hashes:
only version/state/predecessor/reason metadata changes; all editorial/source fields remain
identical. A content/source change requires a newly validated and approved candidate.

Withdrawal validates the immutable public chain but can still proceed if the mutable
private source has drifted. Approval/publication recheck the current private origin and
reject drift. Existing source identities stay immutable; changed evidence must use a new
source identity supported by the established provenance model.

Suppressed meeting pages retain verified official recording titles and links for both
`meeting_video` and `meeting_recording` origins. This metadata listing does not load the
generated contract, citations, or review payloads, and does not change publication eligibility.
It requires compatible public storage, one exact meeting mapping, an unambiguous matched
source link, and agreement with the current private origin's identity and metadata fingerprint.
Unsafe URLs, missing or changed origins, competing session mappings, and ambiguous/rejected
source links are omitted. A malformed generated record can therefore remain unavailable while
independently verified recording metadata stays visible. No recording is inferred by date alone.

## Public configuration and release prerequisites

Default `ENVIRONMENT=production`, `LOCAL_PUBLIC_RECORD_DEMO=false`. Schema absence exposes
official metadata only. Both `ENVIRONMENT=local` and `LOCAL_PUBLIC_RECORD_DEMO=true` are
required to enable the fingerprint-gated meeting 177 demo; it does not enter public search.

`CORRECTIONS_EMAIL` is optional for local work and must be a plain email address. Without
it, the corrections page says contact is pending. With it, record pages and corrections
instructions link to the address. This creates no inbox or submission service.

The local operator trusts the person controlling the host and explicitly attesting to
actions. Actor labels and audit hashes are not authentication, cryptographic signatures,
or proof that factual review occurred; someone with unrestricted SQLite/file access is
outside that trust boundary. No production operator authorization has been implemented.

Before release: independent acceptance review, Greg's contact address, a separately
approved live migration or sanitized export/recovery plan, actual human source review,
record-specific publication decisions, deployment and cache invalidation planning. Search
currently scans local records on demand; larger deployments need a measured performance
budget and an index that preserves the same visibility policy. No old-version public URL
exists. Withdrawal cannot erase third-party copies or caches.
