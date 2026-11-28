# Phase 1 implementation results

November 25, 2026. GPT-6.2 Sol at medium reasoning implemented the simplified local document workflow. GPT-6.2 Astra at medium reasoning independently reviewed the code, identified defects, and rechecked the corrections. Code review is closed with all findings resolved. The fresh-generation demonstration is complete. Greg approved the real King Philip page on November 25 by saying it looks good. Separate desktop/mobile visual QA remains unverified.

## Delivered behavior

`pipeline.local_document_run` imports into a persistent local SQLite copy created with a read-only backup of its source. It prepares supported PDFs and saved BoardDocs text, applies the shared Codex allowance reserve, and publishes each successful meeting snapshot atomically with completed document IDs. New documents can update the same local URL. The report records duplicates, gaps, ambiguous associations, deferrals, and failures. One failed processing attempt can retry on the next Eastern day. A second failure requires attention.

The implementation reuses scraper paths, the Terra subprocess, snapshots, safe rendering, and local preview. Replacement detection and a new cache framework remain deferred. Legacy saved-PDF and replay entry points retain their behavior in separate directories and refuse the integrated pilot directory to protect completion state.

## Verification

- The final full suite passed 323 tests in 44.177 seconds. Output is saved at `tmp/phase1-implementation-20261125/full-final.log`.
- The 12 focused Phase 1 tests passed. Astra independently ran 68 tests across the local pipeline, Terra runner, BoardDocs, and source-check suites.
- Ruff and the diff whitespace check passed. The command's normal `--help` entry point loads successfully.
- A fresh offline rehearsal at `tmp/direct-publication-preview/phase1-final-demo/rehearsal.json` published two meeting pages. The duplicate run started zero jobs. A failed update preserved the prior snapshot. A same-day invocation started zero retries. The next-day retry published the update at the same URL.
- The rehearsal checks page 1 of the second PDF and the retained original agenda link. The second meeting page carries the BoardDocs item citation. Four-board discovery and extensionless CivicPlus input paths are covered by the focused tests.

The rehearsal uses synthetic listings, blank PDF fixtures rendered by Poppler, saved synthetic responses, and simulated allowance readings. It validates integration behavior. It does not measure fresh summary quality or live source reliability.

## Review corrections

The [Astra review](phase1-implementation-astra-review.md) records the initial defects and their resolution. Corrections cover King Philip committee/subcommittee confusion, cross-category CivicPlus conflicts and hidden listing errors, the exact shared allowance bucket, explicit SQLite read-only URI handling, Eastern date cutoffs, writer isolation, and document-specific failure accounting.

## Remaining acceptance evidence

### Fresh integrated Terra run

At 10:23 a.m. Eastern on November 25, the allowance windows permitted a real run. The integrated `run_document_pipeline` processed the saved 42-page official October 19 King Philip packet through PDF rendering, ChatGPT-authenticated Terra at low reasoning, and atomic local publication. The bounded input adapter supplied the saved packet and official URL instead of rediscovering live listings.

Generation took 34.36 seconds. Five-hour usage moved from 34% to 37% and weekly usage from 5% to 6%, as rounded shared-account observations. The raw response exactly matches the published snapshot. A subsequent integrated invocation skipped the completed document with zero jobs and left the snapshot unchanged.

The page is `tmp/direct-publication-preview/phase1-real-kp-20261125/meeting-1.html`. Input, raw output, model events and metrics are retained under run `0b0f1d5ecf3844eab9abc1c35fc0f2ae`. `real-run-evidence.json` stores the input checksum and both reports. Fresh-generation evidence is complete. Greg approved the saved real page on November 25. Separate desktop/mobile visual QA remains unverified.

The read-only allowance observation at 15:12 UTC showed 17% remaining in the five-hour window and 74% in the weekly window. Fresh Terra generation was deferred to respect the approved 25% reserve. The later real run below supersedes this initial deferral.

The browser tool rejected opening the local file URL under its security policy. Desktop and mobile visual QA were not completed, and no alternate browser route was used to bypass the restriction. The exported pages are available for Greg's review. Scheduling, delivery email, recordings, and public deployment remain later phases.

Use the [local runbook](../local-document-runbook.md) for the command and rehearsal. Begin with the saved [King Philip demo](../../tmp/direct-publication-preview/phase1-final-demo/meeting-1.html) and [Plainville School Committee demo](../../tmp/direct-publication-preview/phase1-final-demo/meeting-2.html) when reviewing the local page behavior.
