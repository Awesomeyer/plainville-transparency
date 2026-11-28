# Phase 3 status review — November 28, 2026

This is the pre-implementation checkpoint. Subsequent fixture acceptance work is recorded
in [Phase 3 acceptance results](phase3-acceptance-results-2026-11-28.md).

## Result

Substantial implementation exists, but Phase 3 acceptance is incomplete. The next step is a repeatable daily-workflow fixture suite and rehearsal, followed by correction of failures it reveals. Do not infer readiness for unattended activation from the supporting tests.

The implementation is committed in `2444b88` and pushed to `origin/main`; earlier references to uncommitted code are superseded. This review did not activate a task, send email, call a model, process real media, or open the live database. The installer dry run checked path existence only. Narrow-screen QA remains deferred.

## Comparison with the plan

| Requirement | Implementation observed | Evidence remaining |
| --- | --- | --- |
| Daily entry point, Eastern due date, shared writer lock, catch-up, duplicate suppression | `pipeline.kp_daily`, shared Terra lock, separate Windows runner and installer | Repeatable entry-point tests; concurrent processes, termination/reacquisition and interrupted-day recovery |
| Independent PDF/TelVue discovery and first-listing baselines | Separate discovery branches, persisted baseline IDs, association holds | Successful baseline establishment, failed/empty baseline recovery, delayed older sources, adoption of the existing pilot |
| King Philip scope and association checks | Body-filtered discovery, subcommittee exclusions, title/date/player validation, collision holds | Daily fixture evidence for ambiguous, subcommittee, recording-only and conflicting sources |
| Source priority and stable-page updates | Upcoming documents, recordings newest first, older documents; snapshot/history reuse | Second-meeting agenda-first/recording-first transitions, source ordering, and recovery after publication before bookkeeping |
| Captions first and full-audio fallback | English VTT/SRT selection, caption gap checks, decoded chunk validation, WSL small.en worker, four-hour ceiling | Daily integration of both branches; actual adapter acquisition/transcription timing remains unmeasured by this review |
| Reserve, retry, notifications and retention | Existing reserve gate, attempt state, consolidated persistent notices, 30-day cleanup | Daily fixtures for allowance deferral/unreadable readings, retry/recovery/exhaustion, successful mail recovery, and media retention/cleanup |
| Operator evidence | Atomic state and last-run JSON report; retained run artifacts | Complete acceptance rehearsal output and documented operating instructions |

## Fresh checks

- 76 tests passed across `tests.test_kp_recording`, `tests.test_local_document_run`, `tests.test_recording_pilot`, `tests.test_digest`, `tests.test_early_read`, `tests.test_source_checks`, and `tests.test_terra_runner`. These use fixtures/mocks; they do not establish real service delivery or full daily integration.
- Existing `tests/` contains no references to `run_daily` or `kp_daily`. Thus supporting component tests do not satisfy the plan's daily entry-point acceptance requirement.
- An ephemeral entry-point smoke check used a newly created empty fixture database and mocked discovery/model/mail boundaries. It passed latest-due-day catch-up, completed-day no-op, next-day dependency notices, and pending notices retained after mail failure. It did not exercise successful source processing. The initial smoke invocation lacked the project dependency path and failed to import Jinja2; the corrected invocation passed.
- `scripts/install_kp_daily_task.ps1` dry run passed with `registered=false`, Eastern system timezone, an 08:00 trigger, separate task name, `StartWhenAvailable`, and `IgnoreNew`. No task was registered. The runner uses an interactive signed-in Windows account.

## Recommended next slice

Add `tests/test_kp_daily.py` and a reusable second-meeting rehearsal around the real `run_daily` entry point. Mock only external source/account/model/mail boundaries and use disposable local databases and preview directories. First demonstrate agenda → recording and recording → document updates with retained history at one URL, then cover the failure/restart/baseline/retention matrix above. Exercise process-level locking separately. Record acceptance results and resolve failures before considering live activation.

Coverage start date, live activation, actual mailbox receipt, public release, and narrow-screen QA retain their separate decisions/checks. No functional defect is asserted solely from missing test coverage in this review.
