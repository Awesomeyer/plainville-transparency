# Plainville Transparency project specification

Approved working baseline by Greg, November 25, 2026.

This specification is the current working baseline for product requirements, operating policies, implementation phases, and acceptance evidence. Greg approved it on November 25 with the later decisions explicitly deferred below. Where older project documents conflict with these requirements, this specification governs intended behavior. The current implementation is described separately near the end. Phase implementation and activation retain their applicable authorization boundaries.

## Purpose and scope

Help Plainville residents understand upcoming meeting business and what happened afterward without reading every packet or watching every recording.

Greg deferred expansion to other boards on November 26, 2026. The active implementation and initial release scope is King Philip School Committee. Select Board, Plainville School Committee, and Planning Board remain future expansion targets. Residents use a public website. The existing private digest is a separate service.

The product discovers official materials, generates factual summaries, and publishes them automatically. Recording coverage is part of the first-release target. The implementation sequence below introduces it through a complete King Philip meeting pilot.

## Resident experience

R1. The homepage presents a compact upcoming-meetings section followed by recent King Philip coverage. Residents can open a meeting page. Multi-board filters are deferred with board expansion.

R2. Each meeting has one stable URL. Its identity includes the governing body, date, and sufficient information to distinguish separate sessions on the same date. New sources update that page.

R3. Before the meeting, the page summarizes the available agenda and exhibits. It leads with substantive topics, significant numbers, relevant periods, and proposed actions. It distinguishes proposals and targets from achieved results. Missing materials have a visible status.

R4. After the meeting, recording-based updates lead the page, with agenda and packet context retained where useful. Coverage includes discussion, decisions, votes, and next steps supported by the supplied sources. Prior draft minutes are attributed to their actual meeting date. A scheduled agenda item alone cannot establish a meeting outcome.

R5. Summaries begin beneath the meeting title. Retain access to the official agenda below the summary, source links, AI disclosure, and generation/update dates. Document citations precede video citations. Video links use the label “Video timestamp” with the relevant time. Wording distinguishes generated coverage from official minutes.

R6. Provide a concise overview with access to substantive detail. Explain specialist terminology and abbreviations where needed for residents. Financial reporting distinguishes spending, future commitments, available balances, offsets, and final results. Keep qualifications beside the figures they affect.

## Sources and recording coverage

R7. Use the existing meeting and document identifiers and scraper associations where practical. Retain source URL, source type, saved input, retrieval time, and page or time locators needed for citations. Flag actual ambiguous associations for operator attention. A separate provider-alias and manual association system is deferred.

R8. Process available agenda and packet pages, including exhibits and embedded prior minutes. Label source dates and coverage limitations. The current local runner supports saved PDFs of 1–100 pages. The integrated workflow must define its handling of larger or unreadable documents before claiming support for them.

R9. Use the full recording as the coverage target. Preserve timestamp alignment through caption or transcription processing and summarization. Record the intervals successfully processed and any unavailable or unintelligible intervals. Published coverage describes material gaps. Sampled clips cannot represent a complete meeting.

R10. Distinguish statements made in meetings from established decisions. Attribute uncertain names or passages cautiously. Each substantive recording topic links to a relevant timestamp. Minutes arriving later are a source update whose merge behavior remains to be decided.

R11. The generator uses the supplied official sources and their metadata. Source text is treated as content, rather than executable instructions. External research requires its own defined scope and attribution.

## Generation and publication

R12. Successful generation publishes the generated response automatically. Routine publication has no named-human approval requirement, factual verification pass/fail gate, confidence gate, claim filtering, or automatic editorial suppression/restoration mechanism. Those features were explicitly deferred in the November 18 design.

R13. Ordinary software checks cover supported inputs, successful generation, safe rendering, correct storage, and source association. Public HTTP requests read prepared content. Processing runs outside those requests.

R14. A successful write is atomic. Interrupted, empty, or failed generation preserves the previous published content and records the failed attempt. Automated replacement detection and cached-result reuse are deferred by Greg's November 25 scope revision. Initial integration processes newly discovered materials and records completed work so ordinary daily runs avoid submitting the same completed item again. Content-hash comparisons, cache invalidation, and automatic regeneration for replaced sources are future scope.

R15. Keep source documents, transcripts when used, generated summaries, and basic run details including source references, model/settings, time, outcome, runtime, and failures. Use available before/after allowance readings to observe consumption. Rounded shared-account readings remain estimates. Detailed immutable processing histories, content-addressed artifact storage, and long-term retention of rendered page images are deferred.

R16. Minimize recurring operator work. Show actionable processing failures and pending sources in an operator view or report. Retry limits, backlog handling, and escalation delivery must be defined for unattended operation.

## Approved summary model

Greg approved `gpt-6.1-terra` at low reasoning through the existing ChatGPT-authenticated Codex route as the initial default on November 25, 2026. The November 25 comparison favored Terra slightly over Sol on one packet. Subscription savings were not measured comparatively. Assess its suitability for recording transcripts during the complete King Philip pilot.

## Approved recording transcript approach

Greg approved a captions-first approach on November 25, 2026. Use provider captions when they offer usable coverage and timestamps, with recording transcription as the fallback for missing or unsuitable captions. During the complete King Philip pilot, assess caption completeness, timestamp alignment, names, and significant numbers. Select the transcription backend from observed quality, runtime, and resource use.

## Approved processing cadence

Greg selected one source check per day at 8:00 a.m. America/New_York on November 25, 2026. Newly discovered materials enter processing during that run. Publish each summary as soon as its processing finishes, independently of other meetings in the run. Measure the complete recording pilot before setting a firm completion-time target.

## Approved backlog priority

Greg approved the following processing order on November 25, 2026. Process materials for upcoming meetings first, nearest meeting first, followed by recent meeting recordings, newest first, then older outstanding coverage. This order currently applies to King Philip. Equal priority across the four boards applies if expansion is later authorized.

## Approved allowance reserve

Greg approved a 25% available reserve in both the five-hour and weekly shared Codex allowance windows on November 25, 2026. Before starting a new model job, defer it when either window has 25% or less available. Resume deferred work when both windows exceed the reserve, following the approved backlog priority. An individual job may cross the reserve because its consumption cannot be predicted precisely. Reassess the reserve after measuring routine use. When allowance readings are unavailable, defer new model jobs until a daily run confirms that both windows exceed the reserve. Continue source discovery and retain queued job priority. Show the reading problem in the operator report and include it in the consolidated failure email if it persists through the next daily run. Greg approved this handling on November 25, 2026.

## Approved processing retries

Greg approved one automatic retry during the next daily run on November 25, 2026. If the retry fails, mark the item as needing attention and stop automatic attempts for that version of the source. Continue processing other meetings and retain any existing published summary. Allowance deferral does not count as a failed processing attempt.

## Approved processing failure notifications

Greg approved one consolidated email after a daily run when new items need attention on November 25, 2026. Include the affected meetings, what failed, and any available operator action. Report each unresolved failure once and retain its status in the operator report. Persist notification state so subsequent daily runs can avoid repeating successfully delivered notices. Delivery recovery must preserve pending notices until successfully sent.

This approval covers operational processing failures. It adds a narrowly scoped notification requirement to the earlier design, where exception-email work had been deferred. Greg approved sending processing-failure notifications to the existing private civic digest recipient through the existing email delivery setup on November 25, 2026. Resolve the configured recipient and verify delivery during implementation.

## Source update direction and deferred replacement handling

The intended meeting lifecycle adds newly discovered materials, including later minutes and recordings, at the same meeting URL, with an update date and retained previous versions. Greg subsequently deferred logic for replacements and cached results on November 25 to simplify the project. Automatic detection and regeneration for revised packets or replacement recordings are future work. The initial implementation needs ordinary completed-item tracking, without a content-addressed cache or replacement reconciliation system. When newly discovered sources differ materially, the generated summary should describe those differences.

## Approved resident corrections

Greg approved a “Report a correction” email link on each meeting page on November 25, 2026. Include the meeting URL in the composed message. Greg reviews submitted reports and uses an operator action to publish a correction. Retain the previous version and display a correction note for substantive corrections. Greg approved using a dedicated project address or alias that forwards to his inbox on November 25, 2026. Choose and configure the exact address before public release.

## Approved downloaded recording retention

Greg approved retaining each downloaded recording for 30 days after successful processing on November 25, 2026. After that period, delete the local media copy. Retain recordings with unresolved processing failures until resolved. Keep transcripts, timestamps, source links, and summary versions under a separately defined retention policy so coverage remains traceable. Media cleanup applies to downloaded local copies and must preserve the retained processing records.

## Approved processing record retention

Greg approved retaining source PDFs, transcripts with timestamps, generation details, and summary versions for as long as the meeting remains on the site on November 25, 2026. These retained records support investigation of reported errors and traceability of coverage changes, including when an original source becomes unavailable. The separate 30-day downloaded recording policy applies to the local media files.

## Approved processing host

Greg approved using the existing Windows computer for daily processing on November 25, 2026, building on the scheduled pipeline and signed-in Codex setup. If the computer misses the 8:00 a.m. run, execute the missed run when it next becomes available. Protect against duplicate and overlapping runs.

Greg approved selecting the public hosting provider during the public-release phase, after the PDF and complete-recording pilots establish serving, storage, and cost requirements. The public website must remain available independently of the Windows computer's processing schedule.

## Approved initial coverage boundary

Greg approved starting with upcoming meetings and new materials discovered from an agreed start date, plus the pilot meetings, on November 25, 2026. Select the start date when initial processing is activated. Historical backfill is a separate future task and must not consume the allowance reserved for current coverage without an explicit scope decision. Newly discovered materials may concern an earlier meeting; the discovery cutoff does not exclude those updates.

## Approved resident time display

Greg approved Eastern time throughout the resident site on November 25, 2026, using America/New_York to account for daylight saving time. Display one clear Updated timestamp on each meeting page with its timezone identified.

## Implementation phases and acceptance evidence

Greg explicitly deferred narrow-screen visual QA on November 25 after approving the real
King Philip document page, and authorized continuing to the complete-recording pilot.
The deferred visual check remains open and does not block that pilot.

### November 25 simplicity revision

Greg authorized simplifying Phase 1 to discovering new documents, generating with Terra, saving meeting pages, and recording success or failure. Reuse existing scraper outputs, meeting/document records where practical, the runner, and page rendering. Add only the small amount of completed-job and failure state required. Use one processing command with a readable run report. Broad scraper refactoring, historical listing reconciliation, a separate identity system, and a comprehensive new audit database are deferred. Retained source files and summary versions can use ordinary files and basic metadata.

Keep the allowance reserve, completed-item tracking, safe rendering, overlap protection, and preservation of an existing summary on failure. Acceptance should demonstrate normal operation, multiple meetings, duplicate avoidance, a failed job and recovery, citations, and desktop/mobile readability. Add targeted checks for concrete regressions introduced by the implementation.

Greg approved this sequence on November 25, 2026. Begin with local PDF automation, add one complete King Philip recording to the same page, establish unattended King Philip processing, then deploy publicly. Greg subsequently deferred other-board expansion on November 26. Greg also approved the phase-acceptance approach on November 25. Before advancing, demonstrate normal and failure cases and obtain Greg's review of representative meeting pages. For the complete-recording pilot, check selected passages and timestamps against the complete recording. The table below details the evidence to collect for those reviews.

| Phase | Deliverable | Evidence required to finish the phase |
| --- | --- | --- |
| 1 Local document integration | Automatically prepare local pages from newly discovered meeting documents using Terra | Demonstrate a successful run, multiple meetings, basic source matching, duplicate avoidance, a failed job and recovery, prior-page retention on failure, citations, and desktop/mobile readability. Record runtime and available allowance observations. Replacement handling and cached-result reuse are deferred. |
| 2 Complete King Philip recording | Add full-meeting coverage to the same local meeting page | Account for the complete recording timeline, including any gaps. Check timestamp alignment at the beginning, middle, and end. Review discussion, decisions, votes, speaker attribution, and packet/recording distinctions against selected source passages. Demonstrate a failed transcription or generation and a later successful update. Record elapsed time and resource use. |
| 3 Unattended King Philip operation | Scheduled document and recording processing for King Philip School Committee | Demonstrate ordinary and delayed recordings, ambiguous matches, duplicate runs, restart recovery, newly discovered sources, backlog processing, and configured retry/resource limits. Verify the existing private delivery behavior through appropriate regression checks. |
| 4 Public release | Publish the integrated resident experience | Verify homepage/filter/page navigation, stable URLs, accessible source links, safe rendering, mobile layout, publication consistency across enabled views, deployment recovery, and agreed operational targets. |

Acceptance review assesses whether an implementation phase meets the spec. The phase review does not add an editorial approval step to routine publication.

## Deferred decisions

Expansion to Select Board, Plainville School Committee, and Planning Board is deferred until Greg explicitly resumes that scope.

| Decision | Question to resolve | Needed by |
| --- | --- | --- |
| Processing completion targets | Daily checks and publication as each summary finishes are approved. What completion-time target does the full-recording pilot support? | Phase 3 |
| Recording pipeline | Which fallback transcription backend and maximum supported duration meet the pilot's needs? The captions-first approach is approved. | Phase 2 implementation |
| Correction email configuration | Choose and configure the approved dedicated project address or forwarding alias before public release. | Phase 4 |
| Public hosting provider | Select during Phase 4 using demonstrated serving, storage, and cost requirements. The public website must remain available independently of the local processing computer. | Phase 4 |

Public email notifications, editorial interpretation, public transcript downloads, archive depth, and expanded search behavior remain future scope to define.

## Current implementation and source authority

The saved-PDF Terra runner, local meeting-page preview, and Phase 1 manual document integration exist. Phase 1 has passed the software checks and independent code review recorded in [implementation results](verification/phase1-implementation-results.md). Fresh integrated generation from the saved official King Philip packet is complete. Desktop/mobile visual QA and Greg's page acceptance remain pending. The production pipeline has its earlier Gemini/private digest behavior, and the public-record implementation contains the earlier human-gated workflow. Daily Terra scheduling and the full-recording public flow remain to be implemented.

The approved [September product brief](C:/Users/wehme/Dev/Developer-Vault/10-projects/civic-transparency-v3/notes/public-site-product-brief-2026-09-13.md) establishes audience, board coverage, full recordings, and the resident experience. The [November automatic-publication design](automatic-publication-design.md) supersedes its editorial verification and publication-gate requirements. The [Terra runbook](terra-runner-local-runbook.md) describes the implemented local capability. The earlier [video ADR](adr-002-v3-6-video-transcripts.md) describes the separate private sampled Early Read lane.

The November 25 [Sol output](../tmp/kp-sol-astra-20261125/sol.md) and [Astra comparison](../tmp/kp-sol-astra-20261125/astra.md) informed the approved Terra choice. These local ignored artifacts may require a durable evidence summary before sharing the specification beyond this checkout.

Next, collect the remaining Phase 1 acceptance evidence before advancing to the recording pilot. Resolve deferred decisions at their identified phases. Choose the initial coverage start date when processing is activated. Update this specification when product requirements change, and keep implementation evidence linked to the applicable requirements.
