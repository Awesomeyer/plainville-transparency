# AI-CONTEXT: plainville-transparency-v3

Read this before editing code, running pipeline commands, or touching the database.
See README.md for full command reference and architecture details.

---

## Current phase

### November 29 daily output connected to the private Site

The existing Windows daily runner now sends saved reader pages to the owner-private Site
after successful local processing. A protected Worker updates one R2 reader-bundle object
atomically; no database, second processing task or model call is added. Service/upload
access is Windows current-user encrypted, and was verified through a fresh Task Scheduler
invocation (result 0, unchanged content hash matched hosted readback). Publishing is enabled
by `hosted-site.json` in the active preview. Next ordinary run: November 30 at 08:00 Eastern.
See `docs/chatgpt-sites-hosting.md` and `docs/verification/kp-sites-updater-2026-11-29.md`.
Prior notes saying hosted updates are not connected are superseded. Public access, correction
email selection, phone QA and logging remain deferred. Parent-repo changes are uncommitted.

### November 29 ChatGPT Sites private preview deployed

Greg chose ChatGPT Sites hosting. The owner-only private preview is deployed at
https://plainville-kp-meetings.wehmeyer-greg.chatgpt.site . See `docs/chatgpt-sites-hosting.md`
for the exact Site/version/deployment identity and separate `sites/kp-preview` checkout.
Reuse that Site for updates. `scripts/export_kp_site.py` packages reader pages and prepared
coverage without local databases/transcripts; static browser search/correction context works.
Native deployment succeeded; browser access reached the expected sign-in gate.
The Windows daily job is not connected to hosted updates yet. Next hosting slice: connect
the existing local output to this Site. Public release, phone QA and logging remain deferred.

### November 29 KP resident pages built locally

The automatic preview now has a styled KP homepage with upcoming meetings and recent
coverage, navigation to existing `/meetings/{id}` snapshots, pending-summary source pages,
styled search and a correction page carrying meeting context. The correction email address
is left unconfigured for Greg to choose; the preview collects no reports. Current saved
data has no upcoming full-committee meetings, so the real homepage shows an empty state;
fixture tests cover populated upcoming dates. See `docs/kp-pages-local-runbook.md`.
All 362 tests passed, with desktop inspection of the real homepage/meeting/correction pages.
This is local-only work, uncommitted; public deployment, phone QA and logging remain deferred.

### November 29 narrow-screen QA remains deferred

Greg reaffirmed that phone readability/narrow-screen QA remains deferred. Do not propose
or perform it as work to fill the wait for the next scheduled run. The next operational
check remains the November 30 daily run.

### November 29 runner logging deferred

Greg deferred durable logs for the new King Philip scheduled runner: this is a hobby
project, and Task Scheduler results plus the existing processing report are sufficient
for now. Reconsider logging only if an actual failure proves difficult to diagnose.
The next action remains checking the November 30 daily run; do not add logging as a prerequisite.

### November 29 first discovery run and alert correction

The persisted November 29 daily report completed discovery (215 documents, 10 recordings),
with no generation jobs, processing failures or deferrals. It sent six date-conflict notices.
The task's latest inspected invocation returned 0; ordinary 08:00 execution is not established.
The alerts exposed sick-bank scope leakage, a five-digit year partially parsed as 2202,
and pre-existing archive conflicts treated as current work. Local corrections exclude explicit
non-full-committee sources in pilot parsing, require complete four-digit years, and baseline
old association conflicts while retaining current/pilot and newly discovered conflict alerts.
See `docs/verification/kp-discovery-alert-correction-2026-11-29.md`.
No forced pipeline run or state/database changes were performed. Next: inspect the next
daily report after the correction; fresh unattended generation/transcription remains unverified.

### November 28 Phase 3 task activated

Greg approved activation with coverage starting November 28 and one marked failure-email
test. `King Philip Meeting Pages` is registered and Ready for 08:00 Eastern daily plus
current-user logon catch-up; the next scheduled run is November 29 at 08:00 Eastern.
It uses the approved preview `tmp/direct-publication-preview/phase1-real-kp-20261125`
and its bound source `tmp/phase1-real-kp-source.db`. The source and preview databases
and current page/settings were backed up before activation. No immediate processing run
was started. The test email was submitted successfully, and Greg confirmed mailbox receipt
on November 28. See `docs/phase3-activation-preflight-2026-11-28.md`. Next: verify the
first scheduled run/report. Successful unattended processing is not yet observed.
The task requires the user to be signed in. Public release and narrow-screen QA remain separate.

### November 28 Phase 3 local acceptance

The Phase 3 plan and implementation are committed in `2444b88`. Daily-workflow fixture
tests and a two-meeting rehearsal now cover the real `run_daily` entry point with external
boundaries replaced. See `docs/phase3-local-runbook.md` and
`docs/verification/phase3-acceptance-results-2026-11-28.md` for current evidence and limits.
The shared atomic JSON writer now retries transient Windows permission errors with a
bounded delay. Live activation, the coverage start date, actual mailbox receipt, and public
release remain separate checks. Narrow-screen QA remains deferred. The older instruction
below to derive the Phase 3 plan is superseded by the existing plan and this acceptance work.
Independent review subsequently found and cleared a missing discovery-conflict report for
sources rejected before document insertion. The daily workflow now surfaces these holds
directly during discovery. See `docs/verification/phase3-independent-acceptance-2026-11-28.md`.
No further actionable blockers were found for the bounded local slice; real unattended
operation is still unverified.

### November 28 email digest video transcription removed

Greg requested removing video transcription from the email digest. The digest now sends
meeting video links only, with no automatic audio sampling, transcription or Early Read
insertion. Standalone recording and transcription tools remain separate from this change.
This supersedes older notes describing automatic sampled Early Reads in digest emails.

### November 26 recording pilot approved

The bounded `pipeline.recording_pilot` command is implemented. All 326 tests passed,
and Astra cleared its review after source and timeline fixes. See
`docs/verification/phase2-recording-results.md`. The November 25 attempt deferred at the
allowance reserve. On November 26, Terra processed all 42 packet pages and 2,412 transcript
segments and published recording-based coverage on the same meeting URL in 62.532 seconds.
No reserve exception was needed. The prior packet-only snapshot is retained in run
`b758101f614c4bac97abbb6cc6f9a2be`. Astra's output review found supported figures and dates,
some topic-start rather than exact-vote citations, and an uncertain middle-school vote
reply. See `docs/verification/phase2-recording-output-review.md`.
Greg reviewed the updated recording-based page and approved it on November 26 by saying
it looks good. Next: derive the Phase 3 plan for unattended King Philip processing
from the approved specification. Greg deferred other-board expansion on November 26. Preserve the documented transcript and citation limitations.

Greg explicitly deferred the narrow-screen layout check and approved continuing to the
full-recording pilot after approving the real King Philip document page. The layout check
remains deferred, not passed, and does not block this pilot. The scoped plan is
`docs/phase2-recording-pilot-plan.md`. Reuse the complete October 19 transcript and audio
under `artifacts/meetings/kp-2026-10-19/` and `tmp/kp-transcription-tools/`.
The live caption probe found no advertised captions. Audio spot checks at 120, 4000,
and 8030 seconds confirmed matching topic alignment but exposed unreliable roll-call names
and some unclear closing wording. See `tmp/phase2-caption-probe.json` and
`tmp/phase2-audio-spotcheck.json`. These are limited machine-assisted checks.

### November 25 approved specification baseline

Greg subsequently simplified Phase 1 to one document-processing command, existing IDs and
scraper paths, local pages, and small completion/failure records. Replacement handling,
cached-result reuse, a separate identity framework and a new audit database are deferred.
The revised plan is `docs/phase1-implementation-plan.md`, generated by Sol medium and
revised to address Astra's review in `docs/verification/phase1-plan-astra-review.md`.
Phase 1 is now implemented and code-reviewed. The manual entry point is
`pipeline.local_document_run`; see `docs/local-document-runbook.md` and
`docs/verification/phase1-implementation-results.md`. The full suite passed 323 tests,
with all Astra findings resolved. The offline final demo is under
`tmp/direct-publication-preview/phase1-final-demo/`. The initial fresh-generation deferral is superseded by a successful integrated run of the saved 42-page King Philip packet (34.36 seconds), saved at tmp/direct-publication-preview/phase1-real-kp-20261125/meeting-1.html. The initial deferral was required
by the allowance reserve. Greg reviewed the real King Philip page and said it looks good on November 25. Separate desktop/mobile visual QA remains unverified.

Greg approved `docs/project-spec.md` as the working baseline for product requirements,
operating policies, the PDF/full-recording/unattended-operation/public-release phases,
and phase acceptance. Read it before planning implementation. It supersedes conflicting
older requirements for intended behavior. Deferred decisions are identified by phase.
Next: collect the remaining Phase 1 acceptance evidence before advancing. The completed Sol/Astra
comparison is saved under `tmp/kp-sol-astra-20261125/`.

### November 18 direction

#### Repeatable Terra runner — current checkpoint

Greg authorized Terra for a repeatable **local** saved-PDF → summary → meeting-page flow
using his ChatGPT-signed-in Codex account. Implemented in `pipeline/terra_runner.py` and
`pipeline/codex_account.py`; see `docs/terra-runner-local-runbook.md` and
`docs/verification/terra-runner-completion.md`. The 42-page King Philip demonstration took
40.265 seconds. Shared-account allowance readings moved 73→75% used in the five-hour
window and 53→54% weekly; these rounded observations are not an isolated job charge.
Repeating identical inputs reused the snapshot without another model or allowance call.
All 311 tests pass, including 23 runner tests. The unedited generated response publishes
directly to the local snapshot, without editorial verification, filtering or suppression.
The current preview is `http://127.0.0.1:8771/meetings/177` while its local server runs.
Production, daily scheduling, database and public publication remain unchanged. The one
authorized real demonstration is complete; further model calls or live integration require
their own task scope. Next: review this local result, then scope the daily integration.

#### Fresh Luna model trial

Greg then authorized a like-for-like `gpt-6.1-terra` trial. With the identical prompt and
42 page images at low reasoning, Terra completed in 39.56 seconds with 906 words/seven
sections. Its unedited output and private preview are under
`tmp/direct-publication-preview/terra-kp-20261118/` (port 8770). Limited source comparisons
favor Terra: it read the handwritten chaperone detail correctly and separated TEC from
BICO where Luna conflated starting-enrollment figures. See
`docs/verification/terra-kp-comparison-result.md` for evidence and limits.
Recommendation: Terra for this packet-heavy task; no production model selection or pipeline
change has been made. The later local-runner authorization above supersedes the pending
local adoption decision. No live activation is authorized.

Greg explicitly requested `gpt-6-luna` on the saved King Philip packet through his existing
ChatGPT Plus/Codex login. The one fresh low-reasoning run received all 42 pages as 144-DPI
images and completed in 46.47 seconds with seven sections/1,240 words. Actual unedited output
and its private page are under `tmp/direct-publication-preview/luna-kp-20261118/` (local
preview port 8769); the earlier replay example on 8768 was preserved. See
`docs/verification/luna-kp-trial-result.md` for inputs, usage, code changes and limits.

One handwritten chaperone-count error was observed and left in the raw response. The run
demonstrates a working subscription-authenticated path, not full factual accuracy or a
production model decision. No Gemini/API-key billing, external source retrieval, production
changes, or live publication occurred. The completed Terra comparison above supersedes
the earlier recommendation to consider such a comparison.

#### Direct-publication prototype and scope

**Automatic publication remains the goal.** Greg explicitly deferred factual verification
or a publication pass/fail gate (including whole-summary checks), claim/dependency filtering,
and error suppression/restoration. The intended flow is generate the summary, then publish
automatically; do not reintroduce those deferred mechanisms as prerequisites.

The current design is `docs/automatic-publication-design.md`. Greg subsequently authorized
the bounded local prototype with `autonomous-prototype-loop: Proceed`. The direct path now
exists in `pipeline/direct_publication_preview.py`, using the existing summarizer with a
saved-response adapter and the shared meeting template. The opt-in read-only preview app
is `api/local_automatic_preview.py`; snapshots are separate from the human-gated database.
See `docs/direct-publication-local-runbook.md` and the saved example at
`tmp/direct-publication-preview/kp-20261118-final/meeting-177.html`. No new model/source calls
or live publication occurred. Source links, AI label and publication/update time are retained.
Desktop and 390-pixel browser inspection completed with no observed clipping or overflow.
All 287 tests passed, including 18 direct-prototype tests. Evidence is captured in
`docs/verification/session-2026-11-18-direct-publication.json`; see
`docs/verification/direct-publication-completion.md` for verification and limits.

The Stage 1 engine and its
trial/qualification work remain saved and inactive; exception-email work also remains
deferred. Next: Greg reviews the working direct-publication example, then separately scopes
live integration if desired. Do not resume acceptance of the earlier decision engine.
The local implementation does not authorize live processing, migration, deployment or
enabling public publication. Existing
human-gated code remains unchanged. Earlier pause/blanket-deferral and policy notes below
are historical where they conflict with this direction.

#### Stage 1 local rehearsal implementation

Greg subsequently authorized the bounded Stage 1 implementation via
`autonomous-prototype-loop: Proceed`. The offline synthetic engine is now implemented in
`pipeline/automatic_publication_trial.py`, with strict input/check binding, transitive claim
filtering, private detail/search previews, prior-valid-coverage retention, conservative
material-error quarantine, and deduplicated recipient-free email artifacts. No production
loader, human-action workflow, database, digest or scheduler behavior changed.

The runbook is `docs/automatic-publication-stage1-runbook.md`. A fresh 20-case demonstration
is at `tmp/automatic-publication-trial/stage1-20261117-completion/index.html`, including
the saved partial KP budget comparison; no board is qualified by synthetic checks. Focused
verification now covers 32 tests, including interrupted writes, missing tail events, source
drift, renamed-claim restoration attempts and fake-clock notification deduplication.
The full suite passed 269 tests in 16.412 seconds outside the sandbox; the sandboxed
FastAPI test client stalled creating a Windows socket pair. Saved output is
`tmp/stage1-full-suite-unsandboxed.log`. Ruff and diff checks passed before the pause.
The closeout saved-output review is `docs/verification/publication-trial-stage1-results.json`;
it does not reconstruct unwrapped commands as collector-observed executions.
Browser URL policy blocked local preview navigation; fresh visual QA is not claimed.
Independent acceptance of the saved Stage 1 prototype has not been performed and is
deferred. Its case matrix and real-meeting Stage 2 are not prerequisites for the revised
automatic-publication design.

The earlier paragraph below saying Stage 1 has not started describes the planning checkpoint
and is superseded by this implementation entry.

Greg approved the meeting-page presentation, including the `Agenda` header label and
deduplicated citation support text. Independent code/behavior review found no actionable
in-scope findings, including re-review of the earlier recording-link correction. This
session ran all 237 tests successfully, Ruff and diff checks; fresh visual QA was blocked.
See `docs/verification-public-record-independent-acceptance-2026-11-17.md`.

Greg approved the automatic-publication operating policy and exception email channel in
`docs/automatic-publication-policy-draft.md`: supported independent coverage proceeds;
unclear/dependent claims are withheld; material problems with published coverage need
attention before restoration. This supersedes routine human approval as product intent;
the current human-gated implementation remains unchanged. Numeric trial/failure thresholds
are proposals, not separately approved commitments.

`docs/automatic-publication-private-trial-spec.md` is saved. Stage 1 implementation has
**not started**: no trial engine, tests or executable trial command were added. Only an
evidence baseline was initialized at
`docs/verification/session-2026-11-17-publication-trial.json`; it does not capture the
earlier test run. Next session should resume the bounded local rehearsal from the spec,
using synthetic inputs, dependency filtering, private previews and email deduplication.
Real source/model/media processing, email delivery, live migration, deployment and public
publication remain separate gates. Preserve existing uncommitted work.

The earlier notes below are historical where they still say independent acceptance is
pending or call for reconciling the publication product direction. Production automatic
publication evidence/schema and loader changes still need design and implementation.

### Existing implementation and boundaries

The private v3.5 monitoring loop remains active and unchanged. Public HTTP is query-only:
no ingestion, summarization, migrations, media processing, external calls, or writes.
Do not run `pipeline.status` or open `plainville.db` for the current public-record slice;
the explicit synthetic/disposable-only task boundary supersedes the generic command below.

The September 6 evidence-basis correction is independently accepted; see
`docs/verification-public-record-evidence-basis-acceptance-2026-09-06.md` (57 focused /
203 full tests at that acceptance). Greg accepted the human review/publication policy on
September 7. Its repo copy is `docs/public-record-review-publication-policy.md`.

The new local workflow implements separate preparation, structural validation, human approval,
publication, correction, withdrawal and restoration actions. See
`docs/public-record-operator-guide.md` and `docs/public-record-workflow-spec.md`. Migration 3
adds immutable, hash-linked audit evidence. Editorial contract 1.0.0 and the first two SQL
migrations are unchanged. All mutations use marked disposable databases; live/configured
paths, hard links and filesystem replacement are refused. Public imports exclude pipeline code.

Only an explicitly published record with exact candidate/source approval and valid action
history is public. A valid later draft preserves publication; withdrawal survives later drafts
until fresh approval and explicit restoration. Invalid content/schema/source/version/action
chains fail closed. Legacy summaries no longer render or match public search. Search uses
the same eligible record as the meeting route; home/body lists remain official metadata.
Public history exposes approved notes and dates, never prior claim content or private notes.

Production storage absence is metadata-only. Meeting 177's fingerprint-gated demonstration
requires both `ENVIRONMENT=local` and `LOCAL_PUBLIC_RECORD_DEMO=true`. Corrections email is
configurable but pending Greg's real address; no submissions are collected or sent.

The independent workflow review found P2 F1: suppressed pages omitted official recording links
(`docs/verification-public-record-workflow-independent-acceptance-2026-09-07.md`). The local
correction now lists verified recording metadata independently of generated-record eligibility,
using exact meeting/source linkage, current origin fingerprints, and existing safe-URL checks.
Both recording origin types are covered; ambiguous or unverifiable links remain hidden.
Current checks pass: 87 focused tests, 233 full-suite tests, Ruff and diff checks; both failed
independent probes now pass, and desktop/narrow inspection is complete. See
`docs/verification-public-record-recording-link-correction-2026-09-07.md`.
The correction is ready for independent re-review; acceptance is not declared.
Local simulated approvals do not constitute Greg's factual review. Human factual
support, real publication, live migration/export/recovery, deployment and cache handling
remain release prerequisites. The withdrawn-record legacy-search policy is now resolved by
the accepted September 7 policy and implemented suppression.

On November 15, Greg chose one meeting page that fills in as evidence becomes available.
The official agenda link is in the header. **Meeting updates** shows cited minutes/recording
coverage and documented outcomes when present. **Agenda notes** shows agenda/packet-only items.
Coverage notes identify gaps alongside the available updates. The existing publication workflow
selects the version displayed and searched at the same meeting URL. See the November 15
amendment in `docs/adr-003-public-meeting-record-mvp.md` and the private King Philip layout
examples in `tmp/meeting-updates-preview/`. All 237 tests, Ruff and diff checks passed with
desktop and 390-pixel preview inspection. Independent acceptance remains pending.

v3.6 is governed by the 2026-09-05 amendment to
`docs/adr-002-v3-6-video-transcripts.md`. The manual packet helper remains available. For a
new, non-baseline KP TelVue video, the existing daily pipeline may also generate six local
two-minute `faster-whisper tiny.en` samples and include an explicitly unofficial Early Read
in the sole user's private digest. Generation failure must not block the ordinary video
link. Historical backfill, full-meeting transcription, non-KP processing, and public-site
publication remain outside the approved boundary.

The private digest renders only recording provenance (body, meeting date, title, source)
and a table containing timestamp, agenda label, notes, and confidence in notes.

Always run this before making changes:

```powershell
uv run python -m pipeline.status
```

---

## Database safety

`plainville.db` is the live database. There is no versioned migration/rollback framework or
tested live recovery path. The database helper contains one historical additive migration,
so never treat opening a normal `pipeline.db.DB` connection as read-only.

**Back it up before any bulk operation:**

```powershell
Copy-Item plainville.db plainville.db.bak
```

After every scrape, verify attribution with:

```sql
SELECT body_slug, COUNT(*) FROM documents GROUP BY body_slug ORDER BY body_slug;
```

If one body has a suspiciously large count, the shared-category deduplication logic is not
working. Do not proceed to summarize until counts look correct.

**Why these rules exist:** In v1, an unattended overnight task destroyed the database by
replacing it with a broken symlink. Everything had to be rebuilt from scratch.

---

## Unattended task boundary

Never create or run background tasks (CronCreate, Cowork routines, scheduled scripts) that
modify the database without an explicit backup first and user approval.

The authoritative unattended pipeline is the Windows Scheduled Task `Plainville Transparency
Daily`, which runs the external hardened runner at:

```
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1
```

Do not create a second pipeline surface that also runs `pipeline.scheduler --run-now`.
If adding automation, verify first that the scheduled task is not already covering that work.

---

## External service boundaries

Stop and confirm before:

- Running any scraper against a live source (CivicPlus, BoardDocs, kingphilip.org, Dacast)
- Calling Gemini (costs API quota even on free tier)
- Sending email via Gmail SMTP
- Modifying the Windows Scheduled Task

Safe to run without confirmation:
- `pipeline.status` (read-only)
- `pipeline.source_check` (writes only `source_check_runs` evidence rows, no documents)
- `pipeline.digest --dry-run` (no email sent)
- Tests: `uv run python -m unittest discover -s tests`

---

## Key docs

- `docs/adr-001-v3-5-architecture.md` — accepted architecture decisions
- `docs/adr-003-public-meeting-record-mvp.md` — public record boundary and Phase 1/2 decisions
- `docs/public-record-contract-v1.md` — contract and disposable migration rehearsal commands
- `docs/public-record-operator-guide.md` — local review/actions, synthetic rehearsal, release gates
- `docs/v3-5-verification-plan.md` — current verification plan
- `docs/v3-5-verification-design.md` — verification design
- `docs/run-source-check-evidence-design.md` — source check evidence design
