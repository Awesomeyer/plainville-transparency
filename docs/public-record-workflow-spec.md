# Local review and publication implementation

Accepted policy: [September 7 decision](public-record-review-publication-policy.md).
This slice runs only against marked disposable databases. No live migration or publication.

Contract 1.0.0 remains the editorial snapshot format. Structural validation and its
provenance labels confer no publication authority. Migration 3 adds immutable action
evidence. Each action stores a strict canonical payload and digest: request ID, actor,
UTC time, action, previous action digest, expected predecessor/candidate ID and hash, source-set hash, result
ID and hash, decision, private reason, approved public note, and review checklist/source
observations. An unchanged validated candidate receives approval as a separate event.

The local operator accepts a request JSON file. Human actions require explicit human
attestation and completed checklist with reviewed source URLs, locators and dates.
This is an operator-attested local trust boundary, not identity authentication or proof
of factual review. Tests use simulated humans. Agents must not attest for actual humans.

Prepare records the initial draft and preparation event atomically.
Revise/correct/request-changes append drafts; validate appends a validated
snapshot; publish/restore append published snapshots; withdraw appends withdrawn
snapshots. Every transition requires the exact current predecessor. Publication requires
an approval for that exact validated candidate and preserves all fields except version,
publication state and predecessor/reason metadata. Both canonical hashes are recorded.
Raw snapshot import is restricted to draft/validated private candidates.

One transaction checks the chain, current source identity, request idempotency and
transition, then appends the snapshot and action. Conflicting request reuse fails.
All operator writes use the existing filesystem-bound disposable safeguards. Existing
source/version triggers and new action triggers prohibit update/delete. Migration
compatibility checks include the new DDL and checksums.

The read-only loader validates every snapshot and action before selecting the latest
explicit publish or withdraw. Invalid later content suppresses everything; valid later
drafts preserve publication, and never cancel withdrawal. Only published snapshots with
valid approval evidence supply generated text. Search consumes that same result; home
and body lists contain official metadata only. Legacy summaries are neither queried nor
rendered. Public history contains only dates and explicitly approved public notes.

Absent storage is metadata-only by default. A separate local environment and demo flag
are both required for the fingerprint-gated meeting 177 demonstration. Corrections email
is configurable and absent by default. No submission handling or outbound calls.
