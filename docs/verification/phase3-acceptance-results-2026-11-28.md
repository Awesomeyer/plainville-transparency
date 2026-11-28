# Phase 3 local acceptance results — November 28, 2026

Independent review is complete: see [review and correction](phase3-independent-acceptance-2026-11-28.md).
It found one operator-reporting defect, now corrected and independently rechecked, with no
further actionable blockers for the bounded local slice. The suite now contains 22 daily tests.

## Outcome

The local fixture acceptance slice is complete. `tests/test_kp_daily.py` adds 21 tests around the real daily entry point, with reusable external-boundary fixtures in `tests/phase3_fixture.py`. `tests/rehearse_phase3.py` produces a repeatable two-meeting saved-response demonstration. An independent acceptance review remains appropriate before activation; this is implementation/self-review evidence.

## Evidence

- 352 full-suite tests passed in 46.102 seconds outside the sandbox. The sandboxed full-suite attempt stalled without output and was interrupted; this is not counted as a passing run. The outside-sandbox run completed normally. Its result was observed directly, not captured by the session collector.
- 97 focused tests passed in 18.034 seconds, including 21 daily-workflow tests and the existing recording/document/digest/scheduler/Terra coverage.
- Ruff check passed for all changed Python files; formatting and `git diff --check` passed. The collector records the final Ruff command; it does not reconstruct earlier unwrapped test output.
- The saved demonstration is `tmp/direct-publication-preview/phase3-acceptance-20261128/rehearsal.json`. Two synthetic pages are under its `preview/` directory. Four fixture generations cover agenda → recording and recording → document, preserving meeting IDs, saved inputs and prior snapshots. Duplicate daily invocation performs no generation.
- The earlier status review's installer dry run observed Eastern timezone, 08:00 scheduling, separate task identity, catch-up and overlap settings with `registered=false`. No task was registered in this implementation slice.

## Acceptance coverage

The new tests exercise source priority; first-listing archive baselines and newly listed older meetings; failed/empty listing baseline recovery; adoption of an existing pilot with an older start date and selected meeting ID; source association/collision holds and subcommittee exclusion; caption and synthetic full-audio branches; late documents reusing retained transcripts including the Phase 2 format without `audio_seconds`; reserve versus unreadable allowance and persistent-reading notification; first-failure recovery, second-failure stop, consolidated mail recovery and deduplication; successful media retention through day 29, removal after day 30 while retaining transcript artifacts, and retention of unresolved media; interrupted-day resume after publication; Eastern due-date boundary; and a child process holding the shared writer lock, overlap refusal, termination, and lock reacquisition.

Existing recording tests cover player ID/title/date mismatches, malformed/partial captions, over-limit recordings and incomplete decoded chunks. Existing document and Terra tests cover input limits, prior-page preservation, failed generation and snapshot failures. The new daily tests also verify prior-page preservation on a failed recording update followed by recovery.

## Defect and corrections

A local run encountered a transient Windows `PermissionError` replacing `kp-daily-state.json`. The shared `atomic_json` writer previously attempted replacement once. It now retries only permission-denied replacement up to five times, with bounded delays totaling at most half a second. Persistent denial still raises, retains the prior target, and removes its temporary file. A regression test checks transient recovery and persistent-failure preservation. An initial test fixture also leaked a SQLite connection; explicit closing corrected that test cleanup error.

## Limits and next action

Source discovery, account observations, model output, mail delivery and audio acquisition/transcription are fixture boundaries. The tests exercise application wiring and persistence, not real source availability, model accuracy, real decoding/transcription performance, or SMTP receipt. Actual acquisition/transcription timing remains to be measured; the four-hour ceiling remains provisional. The fixture renderer creates placeholder images and does not establish visual quality. Narrow-screen QA remains deferred.

Review this change independently, then choose the activation date and target preview, verify runtime dependencies and installer configuration, and separately authorize activation and actual failure-email receipt. Public release remains separate. No live pipeline run, real email, source/model/media call, live database mutation, task registration, or public publication occurred. These changes are uncommitted.

Run instructions: `docs/phase3-local-runbook.md`. The earlier `phase3-status-review-2026-11-28.md` remains as the pre-implementation checkpoint.
