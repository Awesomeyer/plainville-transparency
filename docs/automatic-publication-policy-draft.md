# Automatic public publication — historical policy

**Superseded November 18, 2026.** The current authority is
[Automatic publication design](automatic-publication-design.md): generate, then publish
automatically. Factual verification/pass-fail gates, claim filtering and error
suppression/restoration are deferred. The November 17 policy below is preserved as history;
its checks, qualification and restoration requirements are not current publication gates.

Historical status: **Operating policy approved November 17, revised November 18. Not enabled.**

## Approved operating decisions

Greg approved the following summary in this session:

- Supported coverage publishes automatically without waiting for his approval.
- Unclear claims and claims dependent on them are withheld; independently supported coverage still publishes automatically. Broader uncertainty withholds only the affected coverage, or all generated coverage if it cannot be isolated safely.
- Material errors or source conflicts affecting published claims require attention before the affected withdrawn coverage is restored.
- Exception notifications use email through the existing project email setup. Each email identifies the meeting, what published or was withheld, the evidence/problem, and a specific next action. Send one notice per issue; notify again only on a material change.
- Test the process privately before enabling automatic public publication.

This approval establishes policy direction and the notification channel. It does not authorize implementation, live processing, migration, deployment, enabling automatic publication, or sending emails. The proposed numeric qualification and persistence thresholds below were not separately confirmed and remain trial-design proposals.

## Purpose and authority

Routine, supported meeting coverage should publish without Greg approving each record. Unclear material should produce visible gaps rather than a standing review queue. Coverage begins with Select Board, Plainville School Committee, King Philip School Committee, and Planning Board.

This records the direction Greg approved in the September 13 public-site product brief and confirmed in this session. It supersedes the September 7 routine named-human approval requirement as the intended product policy. The existing human-gated implementation remains operative until a replacement is separately authorized and verified. Policy approval does not authorize live processing, a migration, deployment, or real publication.

## What residents see

Keep one stable meeting URL. Put the Agenda link in the header; show supported Meeting updates with citations and coverage gaps, then Agenda notes. Factual summaries must distinguish discussion, proposals, decisions, votes, and assigned actions. Generated coverage is labeled AI-assisted and is never presented as official minutes.

Publish supported portions as soon as they pass the checks below. Show what sources and portions were covered, what remains unavailable or unclear, and when coverage was last updated. Do not describe sampled clips as full-meeting coverage. Public transcripts and editorial interpretation remain out of scope.

## Publication decisions

| Situation | Automatic behavior | Greg's involvement |
| --- | --- | --- |
| Official agenda/packet with verified meeting identity and supported factual notes | Publish Agenda notes; do not imply the meeting occurred or an outcome was established | None |
| Official recording/minutes with verified identity and directly supported discussion or presentations | Publish supported updates and source locators; disclose coverage gaps | None |
| Clearly supported decision, vote, or assigned action | Publish only if the outcome-specific checks below pass | None routinely |
| Unclear words, names, figures, speaker identity, or outcome | Omit the affected claim or mark the topic unresolved; publish unrelated supported content | No required task |
| Missing/inaccessible recording or incomplete processing | Keep supported existing coverage and report the gap; do not infer outcomes | Only for persistent failures |
| Source mismatch, unsafe URL, failed integrity, or unreliable claim verification | Do not publish the affected candidate; preserve a still-valid publication when safe | Escalate only if consequential or persistent |
| Credible material error in published coverage | Suppress the affected generated version across detail/search; retain verified official links and an appropriate notice | Notify Greg for an actionable correction decision |
| Competing official accounts or a changed source that could invalidate a published claim | Suppress affected generated coverage pending resolution; do not silently choose a convenient account | Notify Greg when material |

An uncertainty about one topic must not block unrelated verified topics. If the system cannot safely isolate affected claims, suppress the generated record for that meeting. A failed new candidate alone must not withdraw an older publication whose sources and support remain valid.

## Required checks before automatic publication

All checks must pass for the exact candidate and exact source set being published. Persist results; a model confidence score, a disclaimer, or passing software tests cannot substitute for source support.

1. **Official identity and matching.** Approved official host, safe URL, governing body, meeting date, and unambiguous meeting/session association agree. Reused dates and adjacent meetings must not be matched by date alone. Ambiguity blocks the affected source.
2. **Evidence identity and coverage.** Record source retrieval time and content fingerprint where bytes are available. Recording metadata fingerprints identify metadata only. Save processing provenance, transcript/caption identity, media identity evidence available to the processor, processed intervals, gaps, and failures. An inaccessible or changed source must not inherit an earlier pass without checking which evidence remains valid.
3. **Claim support.** Every substantive factual statement, including headline and overview, maps to official evidence with a page or recording interval. A separate verification pass checks the proposed wording against the actual cited excerpt and necessary surrounding context. It must be able to reject or abstain. Its failure or unavailability blocks those claims. Record what evidence it checked; do not treat a generator checking its own prose without source access as verification.
4. **Exactness where it matters.** Verify names, units, periods, amounts, percentages, and attributions. Do not silently repair uncertain figures or convert a speaker's estimate into an established fact. Derived arithmetic must be reproducible from cited inputs and labeled as calculated.
5. **Outcome checks.** Decisions, votes, and assigned actions require explicit recording/minutes evidence of the outcome, not an agenda item, discussion, or proposed motion. Verify amendments, the actual disposition, scope and conditions; publish vote counts or named votes only when each is recoverable. An assigned action needs an explicit task and recipient; a deadline is included only if stated. If required context is missing, retain a discussion summary and mark the outcome unresolved.
6. **Publication integrity.** Contract, source linkage, immutable version/action history, expected predecessor, safe rendering, and source checks pass. Publish the candidate and its evidence atomically; retries are idempotent. A newer draft must not expose private content or undo withdrawal. A new automatic policy must never masquerade as a human approval.
7. **Public consistency.** Detail, search, snippets, lists and future exports use the same eligible version. Withdrawal removes generated text everywhere under site control. Prior erroneous text and private review notes stay private. Verified official sources remain accessible independently.

## New sources, corrections, and restoration

New materials may add coverage automatically after the same checks. Minutes do not silently overwrite a recording-backed account: compare outcomes and preserve attribution when sources differ. A source change triggers a fresh support decision for dependent claims.

Routine additions and verified non-material fixes may publish automatically with a dated public change note when meaning changes. Do not automatically replace or restore a version withdrawn for a credible material error. Greg approves the resolution for that case; the replacement still passes all source and integrity checks. Record a human override explicitly, including its reason and exact version, without rewriting automated evidence.

Before public launch, provide a working corrections contact selected by Greg. Do not publish submitter details or promise a response deadline. Withdrawal must cover site-controlled caches; third-party copies cannot be guaranteed erased.

## When to involve Greg

Create one actionable notice per unresolved incident, linking the affected meeting, evidence, impact, current public state, and recommended action. Avoid repeated notices for unchanged incidents. Missing material or unclear content normally remains a visible gap.

Proposed persistence threshold: notify after three consecutive scheduled checks fail for the same priority source spanning at least 24 hours. Material errors and possible wrong-meeting publication warrant immediate notification. Greg selected exception email through the existing project email setup. Scheduling, thresholds and implementation remain to be specified; this policy creates no automation or messages.

## Qualification before enabling automatic publication

First run the proposed decision process privately in shadow mode. Its candidate decisions must not publish. Use at least two completed meetings per initial board (eight total), plus targeted fixtures for missing evidence, ambiguous identity, unclear audio, figures, amendments, competing sources, source drift, corrections, withdrawal and retries. Human source review of this qualification sample checks every proposed published claim. Existing pilot material can contribute, but does not prove the other boards work.

Required acceptance evidence:

- No unsupported proposed published claim or incorrect meeting attribution in the qualification set. Any failure requires a bounded correction and fresh checks of affected cases; a clean sample is evidence, not a guarantee of future accuracy.
- Unclear claims are omitted or marked unresolved while unrelated supported coverage survives. A readable recording is processed across its available duration, with explicit accounting for gaps and no unsupported completeness claim.
- Outcomes, figures and citations survive independent adversarial review. Draft/privacy, search, withdrawal, source-link and read-only public-route regressions remain green.
- Measure source discovery delay, processing-to-ready time, cost per meeting, and human interventions. Include successful and failed attempts. Set an approved operating budget, retry limit and latency target from those measurements before enabling unattended production; do not invent a speed or cost promise now.
- Demonstrate an automatic publication decision, safe refusal, correction/withdrawal, source drift, and recoverable interrupted operation on disposable fixtures. Verify cache invalidation before public deployment.

Enable each board only after its source adapters and shadow results qualify. A failure on one board need not disable already-qualified boards unless a shared component is implicated. Record the policy version and a reversible disable switch for automatic publication; disabling it preserves valid existing coverage and official source access.

## Implementation and release boundary

Reuse the current read-only public renderer, shared eligibility loader, immutable snapshots, audit history, source checks and disposable-database safeguards. Design versioned machine verification/publication evidence and corresponding loader/schema changes explicitly. Preserve historical human approval evidence; do not rewrite the existing policy file as if automation were already implemented or relabel an agent as a human reviewer.

Keep the private digest and sampled KP Early Read separate. This draft authorizes neither public full-recording processing nor a new scheduler path. Subsequent implementation should begin with a bounded synthetic/disposable shadow-mode slice. Production requires separate authorization for source/media access and processing, cost limits, data migration/recovery, operator access, corrections contact, deployment, and enabling automatic publication.

## Approval and next step

Greg approved this operating model: **routine supported coverage publishes automatically; uncertainty becomes a visible gap; human review is exceptional for material corrections and persistent failures.** Exception email is the approved notification channel. The three-check/24-hour notification threshold and eight-meeting qualification sample remain proposed defaults. Numeric budget and latency targets remain to be set from the private trial.

The next task is a concrete shadow-mode implementation specification showing the evidence format, checks, failure behavior, exception-email deduplication, and disposable tests. Existing publication behavior stays unchanged until that implementation is separately authorized and accepted.

## Sources

- Approved Vault public-site product brief, September 13, 2026: `10-projects/civic-transparency-v3/notes/public-site-product-brief-2026-09-13.md`.
- Current repository policy: [human review/publication](public-record-review-publication-policy.md).
- [Current workflow specification](public-record-workflow-spec.md) and [contract](public-record-contract-v1.md).
- [Independent local implementation review](verification-public-record-independent-acceptance-2026-11-17.md).
