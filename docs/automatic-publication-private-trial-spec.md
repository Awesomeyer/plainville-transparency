# Private trial of automatic publication

**Earlier gated trial deferred, November 18, 2026.** Preserve Stage 1 as inactive reference
work. Automatic publication itself remains the goal under the revised
[direct publication design](automatic-publication-design.md). Verification, pass/fail gates,
claim filtering and suppression/restoration are deferred; this trial is not a prerequisite.

Status: **Stage 1 local implementation authorized and built, November 17, 2026. Synthetic
decision mechanics only; independent acceptance pending. No real-meeting processing.**

Implementation/run instructions and limits: [Stage 1 runbook](automatic-publication-stage1-runbook.md).
The case matrix and Stage 2 gates below describe the historical trial only. They are not
acceptance conditions for the revised automatic-publication path.

Historical policy: [November 17 operating decisions](automatic-publication-policy-draft.md).
Current direction: [Automatic publication design](automatic-publication-design.md).

## What this trial will prove

A resident should receive supported coverage without waiting for Greg. Unclear claims and claims dependent on them stay out, while independent coverage still appears. A material problem affecting an existing publication should produce one useful exception email and prevent automatic restoration of the affected withdrawn coverage.

The trial will show these decisions privately. It must not publish real records, send email, modify the daily pipeline, or treat simulated decisions as human approval. Greg reviews the trial result rather than becoming the routine approval step for each meeting.

## Two stages

1. **Local decision rehearsal.** Implement and test decision rules against synthetic evidence plus already-saved, reviewed pilot artifacts. This stage needs no source retrieval, model call, media download or transcription. It proves decision mechanics and output presentation, not factual-verification accuracy.
2. **Real-meeting shadow trial.** Exercise the complete proposed preparation and source-verification process privately on representative meetings. Source access, full-recording processing method, backend/model use and cost limits must be selected and authorized before execution. Never pass synthetic verification results off as evidence from this stage.

Neither stage changes the production eligibility loader or existing human action requirements. An offline preview can demonstrate what would be visible after an automatic decision without inserting an actual published snapshot.

## Meeting selection

Proposed qualification set: two completed meetings for each of the four initial boards, eight total. For each board, choose one meeting with ordinary presentations/discussion and one with recoverable motions, amendments or votes. Verify that agenda and official recording refer to the same session. Inventory available sources before selecting dates; do not claim that eight usable meetings have already been located.

Use October 19, 2026 King Philip as the initial worked example. Its existing saved pilot covers the FY27 Q1 budget and MCAS presentations. Those reviewed claims can test factual comparison, but this partial pilot does not qualify as full-meeting coverage or as an outcome/vote example. Processing the remainder would be new work. The local checkpoint is `tmp/kp-public-pilot-2026-10-19/resume.md`.

Each board also needs failure cases. Synthetic cases may supply rare failures, but cannot establish that the board's actual recording/caption and document sources work. Missing sources are recorded as gaps; do not silently substitute another meeting or call a failed attempt a success.

## Inputs and saved evidence

Use one ignored local run directory under `tmp/automatic-publication-trial/<run-id>/`; never reuse a prior run's verification as a new result. Keep real pilot claims private. Include:

| Artifact | Required content |
| --- | --- |
| `manifest.json` | Run ID, UTC time, policy/checker versions, board/meeting/session identity, source identities, byte hashes where available, original URLs, retrieval times, local artifact paths, processing/backend configuration |
| `coverage.json` | Recording duration, processed intervals, gaps/failures, transcript/caption and media identity evidence; document pages inspected; clear distinction between partial and complete coverage |
| `candidate.json` | Proposed headline, overview, claim IDs, claim text/type, citation locators and source keys, claim dependencies and caveats; private candidate only |
| `checks.json` | Candidate/source hashes; individual identity, source, support, outcome, rendering and integrity check results; evidence excerpts/context actually inspected; checker identity/version; pass/fail/unresolved and reason per claim |
| `decision.json` | Included and withheld claim IDs/reasons, decision type, prior shadow version, incident state, timestamps and hashes binding the decision to its exact inputs |
| `preview.html` | Meeting page assembled only from included claims; official links, Agenda label, coverage gaps and citations; clear private trial label |
| `exceptions.json` and optional `.eml` | Incident ID, category, meeting, impact, action requested, deduplication state, and rendered email preview; never submitted to SMTP |
| `metrics.json` | Discovery/processing/ready timestamps, delay, attempts/retries, usage/cost when available, human actions, failure outcomes; unknown values stay unknown |

The current public editorial contract may be reused for compatible content, but must not be changed merely to store trial-only claim dependencies or checker evidence. A separate strict trial format should reject unknown/missing required fields and mismatched input hashes. Production action evidence remains untouched. Design any future production schema/contract change as a separate migration slice.

## Decision procedure

1. Confirm a unique official meeting/session match, approved safe source URLs and evidence identity. Reject a mismatched source rather than borrowing verification from a nearby meeting.
2. Prepare factual claims with explicit source spans and dependency IDs. Headline and overview are claims too. A missing dependency or dependency cycle prevents publication of affected claims.
3. Verify against the underlying source excerpt and necessary surrounding context, independently of the generator's asserted support. The verifier returns supported, unsupported or unresolved with its evidence and reason. It cannot pass an unchecked claim. A transcript cannot establish text shown only on an unread slide; inspect the visual/document evidence or omit that figure.
4. Apply outcome checks for actual disposition, amendments, vote counts, assigned recipient and stated deadline. Missing evidence means unresolved, not an inferred decision. Calculated values retain their cited inputs and reproducible calculation.
5. Exclude failed/unresolved claims and the transitive set of dependent claims. Recompute and reverify any headline/overview that summarizes removed claims. Never keep the old overview unchanged if it implies a withheld outcome.
6. Assemble the remaining independent claims and coverage notes. If no generated claim qualifies, show official metadata/sources and coverage pending. Write `would_publish`, `would_publish_partial`, or `would_withhold` to the private decision file.
7. Compare with the last shadow publication. A rejected new candidate alone preserves an independently valid prior publication. Evidence that undermines prior published claims produces `would_suppress` for the affected coverage; if safe claim isolation is impossible, suppress the generated record. A material-error incident cannot automatically restore its affected withdrawn coverage.
8. Record the version and evidence decision together using an atomic local write. Retry with the same input/action identity returns the same result. Changed candidate/source/policy/checker hashes require fresh checks. Unreadable/corrupt integrity evidence fails closed for the affected shadow state.

The first local rehearsal uses explicitly synthetic checker outcomes. The real-meeting stage must plug in a source-accessing verifier and record its actual results. An empty verifier, generator self-assertion or invented confidence score must fail qualification.

## Required case matrix

| Case | Expected private decision |
| --- | --- |
| Clear agenda/packet | Agenda notes; no established outcome inferred |
| Clear presentation plus unclear independent topic | Publish supported presentation; flag unresolved topic; no approval request |
| Unclear amendment changes final amount | Withhold final amount and dependent summary; publish independent items |
| Uncertain outcome affects entire generated account | Official sources and coverage pending; no fabricated conclusion |
| Wrong date/body, competing session mapping, unsafe URL | Reject affected source and dependent claims |
| Unreadable slide or uncertain name/number | Withhold exact claim unless separate inspected evidence resolves it |
| Recording has unprocessed intervals | Publish only supported portions with gaps; never claim complete coverage |
| Clear motion with amendment and final disposition | Publish precise supported outcome; omit unrecoverable vote detail |
| Minutes and recording materially disagree | Attribute defensible differences or withhold affected outcome; unrelated claims remain |
| Failed later candidate with valid earlier coverage | Preserve earlier shadow publication |
| Material contradiction/error in prior publication | Suppress affected generated coverage; preview one actionable email |
| Later draft after material-error suppression | No automatic restoration of affected coverage |
| Source drift or changed checker/policy/candidate | Prior check cannot authorize new content; reverify dependencies |
| Retry/interruption or duplicate incident | Consistent version decision; no duplicate event/email preview |
| Corrupt decision/chain, broken dependencies or forged human approval | Reject/fail closed; no human attestation manufactured |
| Search and withdrawal | Same eligible shadow claims on preview/detail/search; no suppressed snippets or private fields |

## Exception email behavior

Channel approved: existing project email setup. Trial delivery is disabled in code by construction: write email artifacts locally; do not call the existing digest sender or SMTP. A future delivery adapter is separate from preparation.

Incident identity is stable across retries: board/source/meeting and problem category define the incident; store the affected scope and current impact separately. Repeat observations update the same incident. A new message is justified only by a material change: changed affected coverage, new evidence that changes the decision, changed required action, or resolution. Changing a timestamp, wording, attempt count or exception stack alone does not justify another email. Resolution may generate one concise closing notice.

Proposed source-failure trigger remains three consecutive failed scheduled observations over at least 24 hours; test using a fake clock rather than scheduling or waiting. Ordinary missing material/unclear content creates a visible gap, not an email approval queue. Immediate exception candidates include credible material errors and wrong-meeting publication. Store the trigger decision and reason so it can be audited.

Example email preview:

> Subject: Plainville coverage needs attention — [board], [meeting date]
>
> What happened: [specific evidence conflict or material error].
> Public impact: [affected coverage withheld/suppressed; independent coverage remains].
> Evidence: [official links and exact locators].
> Needed from you: [one concrete resolution decision].
> Review: [private review location; real authenticated operator destination is a release prerequisite].

Do not include private submitter details, secrets, full internal diagnostics or withdrawn claim text unnecessarily. The real recipient and valid production review destination must be configured and confirmed before delivery is enabled.

## Acceptance and review

Local rehearsal passes when every case above produces the expected included/withheld claim set, candidate/source/check binding, incident behavior and rendered result. Inspect actual HTML/email outputs. Test boundaries and independent claim behavior; do not merely compare output to the same implementation logic. Keep the existing 237-test baseline and public read-only/visibility regressions green.

The real-meeting stage qualifies a board only after both of its meetings have been processed and source-reviewed. An independent reviewer must inspect every proposed published claim, including headline/overview, against original evidence and necessary context. Automated checker output is not ground truth. Record unsupported-claim, wrong-meeting, incorrect-outcome, missed-material-topic, citation and gap-disclosure errors separately. Report failures and withheld coverage as well as successes.

No unsupported proposed published claim or incorrect meeting attribution is acceptable in this qualification set. A failure requires correction and a fresh affected-case run. Passing a small sample does not establish a general accuracy rate. Review whether excessive withholding makes technically safe output useless; unresolved quality problems block qualification rather than lowering the evidence standard.

Measure information quality/completeness, processing delay, cost and Greg's actual interventions. Do not set production latency, retry or spending promises until measured results support them. A final report must state which boards qualify, what remains unverified, failures and fixes, operational costs, notification examples, and the recommended next bounded slice. Independent rendering/accessibility review remains required where browser access is available; unavailable checks stay explicit.

## Original proposed slice and remaining gates

Greg subsequently authorized **Stage 1 only** with `autonomous-prototype-loop: Proceed`.
The implemented local rehearsal preserves the current public loader, human-action workflow,
database and private digest. Independent acceptance is the next meaningful review boundary.

Stage 2 requires a separate concrete execution brief identifying the actual eight meetings, source/media method, verification backend, permitted external calls, budget/retry limits and private artifact storage. Live database migration, production publication evidence, operational scheduling, email delivery and deployment stay outside both the planning task and Stage 1 implementation.
