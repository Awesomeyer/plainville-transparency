---
type: decision
project: civic-transparency-v3
status: active
decision: accepted
approved_by: Greg
approved_date: 2026-09-07
tags: [public-records, human-review, publication]
date: 2026-09-07
---

# Public record review and publication workflow

Greg approved this product policy on September 7, 2026. It is the accepted basis for the next local implementation slice on marked disposable fixtures. This approval does not approve factual support for individual records, live migration, deployment, commits or public publication.

## Intended result

A resident sees a meeting record only after a named human has checked its factual support and explicitly chosen to publish it. Corrections retain an audit trail. Withdrawal removes generated claims everywhere the site presents them, while preserving access to official documents.

For the first release, Greg is the reviewer and publisher. The same person may prepare, review, and publish a record, but those are distinct recorded actions. Agents may prepare material and run structural checks; they cannot supply the human approval.

## Verified starting point

The September 6 evidence-basis acceptance report closes the corrective slice with no actionable findings and reports 57 focused / 203 full tests, Ruff, and diff checks passing. This design pass inspected that report and current code; it did not rerun those tests.

The contract already has `draft`, `validated`, `published`, `superseded`, and `withdrawn` states, immutable version chains, and `unreviewed`, `reviewed`, and `approved` provenance labels. Those labels alone do not establish who reviewed which claims. The current loader makes both validated and published versions eligible, preserves an eligible version beneath a later draft, and suppresses invalid chains. Search independently queries legacy summaries. The corrections page has instructions but no contact channel.

## State transitions

Use existing state names, with the following meanings. “In review” is work on a validated candidate, not a new public state. “Invalid” is a computed integrity failure, not an editorial decision.

| Action | Result | Required condition | Public effect |
| --- | --- | --- | --- |
| Prepare or revise | draft | Identified preparer and source material | Candidate stays private |
| Validate | validated | Contract, source identity, linkage, schema and integrity checks pass | Candidate stays private |
| Request changes | new draft | Human records specific issues | Existing publication remains unless separately withdrawn |
| Approve | validated, with approval evidence | Human completes factual review of exact candidate and source set | Approval alone does not publish |
| Publish | published | Explicit human action; approval and integrity rechecked | New version becomes public atomically |
| Prepare correction | new draft | Reason and predecessor recorded | Existing publication remains if still supportable |
| Publish correction | published replacement | Fresh review and explicit publication | Replacement appears with a public change note |
| Withdraw | withdrawn | Named human and recorded reason | Claims disappear; a withdrawal notice remains |
| Restore after withdrawal | new reviewed, published version | Reason, fresh approval and explicit publication | New version appears; withdrawal history remains |

Supersession means a published replacement has taken over. Do not create a terminal superseded version without a replacement. A new draft or validation after withdrawal must not revive an older publication. The latest withdrawal remains effective until a later explicit publication.

Content revisions and state changes must preserve existing immutable rows. Use appended version snapshots and append-only action evidence; never update a stored contract in place. Approving an unchanged candidate can append review evidence without rewriting that candidate. Publication creates a new immutable snapshot and records both the approved candidate hash and final published hash, because publication state/version metadata changes canonical JSON. All editorial content and source evidence must match the approved candidate exactly; otherwise require new review.

## Human factual review

The review packet shows the complete candidate, previous-version differences, evidence basis, official sources, and claim-to-citation mapping. The reviewer checks:

- Meeting/body/session identity and source matching.
- Headline and overview as well as every important item, decision, vote and action against the cited official evidence; add citations or revise unsupported narrative.
- Whether source locators support the exact wording, attribution, vote count and outcome certainty.
- Agenda-only limits, missing evidence, caveats, source completeness and AI disclosure.

Approval records reviewer identity, UTC time, candidate version/hash, source fingerprints, checklist results and notes. A metadata fingerprint for a recording identifies its metadata; it does not prove the reviewer watched the cited segment or that media bytes are unchanged. Record the reviewed URL, locator and review date without claiming stronger verification.

A content or source change invalidates approval. “Reviewed” means examined; only an explicit approval permits the separate publish action. Approval cannot be inferred from passing tests, an agent completion message, or a provenance label in submitted JSON.

## Public visibility

The same read-only eligibility decision must govern detail pages, search, body/home listings, snippets and any public exports introduced later.

| Effective condition | Meeting page | Search and lists |
| --- | --- | --- |
| Draft, validated, or approved but never published | Official metadata/documents; no generated record | Official-title/metadata matches only; no generated text |
| Published and valid | Reviewed record, sources, evidence limits, publication/review dates | Current published text can match and supply snippets |
| Published with a later valid draft | Current publication remains | Only current published content is searchable |
| Withdrawn | Minimal notice, withdrawal date and suitable public reason; official sources | Official-title matches may remain with status; no withdrawn claim matches/snippets |
| Invalid storage/content/chain | Plain “Record temporarily unavailable” notice; independently valid official metadata | No generated-text matching or snippets; official metadata only where independently reliable |
| Replaced publication | Latest publication with change note | Current publication only |

Accepted initial scope: remove legacy AI summaries from public rendering and search matching across the site. Keep private digest behavior unchanged. This gives residents one consistent rule for generated public content, including meetings that have no persisted record yet. A query matching only hidden summary text must return no result attributable to that text; merely hiding its snippet is insufficient.

Public history initially shows dates and concise approved correction/withdrawal notes. Retain full previous content privately for audit; do not expose old erroneous claims through version URLs. Never render internal diagnostics, private review notes or unsupported content in a withdrawal notice.

Production must require the publication gate even if public tables are absent. The meeting 177 fixture can remain an explicit local demonstration, but schema absence must not activate it in production. Deployment must account for cached pages and snippets; withdrawal cannot promise erasure from external caches.

## Operator workflow and integrity

Start with a local review packet and explicit local actions, using marked disposable databases for implementation and acceptance. The public application remains query-only. The first slice does not need a web admin interface.

Store append-only action evidence containing actor, action, timestamp, candidate and resulting version/hash where applicable, source-set hash, expected predecessor, review decision, private reason and separately approved public note. Enforce valid transitions and stale-candidate rejection at the write boundary, not only in the interface. Record publication/withdrawal and their evidence in one transaction. Repeating an identical action is idempotent; conflicting reuse is rejected. Self-declared JSON approval is insufficient.

Resolve visibility by the latest valid explicit publication or withdrawal, with chain-integrity checks taking precedence. A malformed later draft still fails closed under the accepted integrity rule. A valid later draft does not hide a supportable publication. Preserve private pipeline rows, delivery flags, source identities, version immutability and existing database protections.

## Corrections intake

Use a dedicated email address linked from every record and the corrections page. Greg must supply the address before public launch. Ask for the page URL, disputed text, official evidence and explanation. Greg manually triages submissions; do not promise a response deadline before choosing a sustainable schedule. Confirmed material errors lead to withdrawal or a reviewed replacement. Do not publish submitter details.

## Acceptance criteria for implementation

1. A structurally valid but unapproved record cannot publish or appear publicly; an approval action alone remains private.
2. Publication requires a named human decision bound to unchanged reviewed content and sources. Forged JSON labels, changed candidates and stale-predecessor actions fail.
3. Publication and audit evidence either both commit or neither commits. Repeated identical requests do not duplicate events or versions.
4. A correction draft preserves the current publication; an approved replacement switches it atomically and includes a public change note.
5. Withdrawal suppresses claim rendering, legacy fallback, text-only search matches and snippets on every public surface. A later draft cannot undo withdrawal; restoration requires new publication.
6. Invalid or ambiguous storage remains suppressed. Valid official metadata remains available only when independently trustworthy.
7. Public requests cannot write, generate, retrieve sources, or invoke operator actions. Before/after disposable-database bytes and attempted-write tests confirm this.
8. All legacy-summary-only queries are excluded from public search. Official-title results link safely to the applicable metadata/record state. Production schema absence cannot expose the fixture.
9. Desktop and narrow layouts make publication state, citations, evidence limits and correction notices readable. A withdrawal never exposes the removed text in page metadata or history.
10. Audit/version immutability and private-data preservation are verified on marked disposable fixtures. Existing regression checks remain green.

## Accepted decisions and next slice

Approved policy bundle: Greg may review and publish; validated/approved candidates stay private; legacy AI summaries leave public pages/search; withdrawals retain official links and minimal notices; full obsolete content stays private; corrections arrive by email.

Next, implement the local review/action workflow and shared public visibility rules together on disposable fixtures in the Plainville project task. Record the accepted policy in the project repository, update the ADR's former validated-version eligibility rule, and specify compatible schema/contract changes before coding. A later release decision still covers live migration or sanitized export, deployment, contact address and publication of particular reviewed records.

## Sources inspected

- `C:\Users\wehme\Dev\plainville-transparency-v3\docs\adr-003-public-meeting-record-mvp.md`
- `C:\Users\wehme\Dev\plainville-transparency-v3\docs\public-record-contract-v1.md`
- `C:\Users\wehme\Dev\plainville-transparency-v3\docs\verification-public-record-evidence-basis-acceptance-2026-09-06.md`
- Current `api/public_record_contract.py`, `api/persistent_public_records.py`, `api/routes/public.py`, and `api/templates/corrections.html` in that repository.
