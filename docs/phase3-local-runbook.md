# Phase 3 local daily-workflow rehearsal

Phase 3 prepares King Philip meeting-page updates in a dedicated local preview. It is separate from the private digest and does not activate public publication. The plan is `docs/phase3-implementation-plan.md`.

## Offline acceptance

From the repository root, using the installed Python with project dependencies:

```powershell
python -B -m unittest tests.test_kp_daily tests.test_kp_recording
python -B -m tests.rehearse_phase3 --output tmp/direct-publication-preview/phase3-new-rehearsal
```

Choose a fresh output directory. The rehearsal creates its own synthetic database and uses saved-response generation, a fixture account, synthetic PDFs, captions/audio results, and captured email messages. No source, model, audio or mail service is called. It runs the real daily entry point and snapshot writer. `rehearsal.json` records the transitions; `preview/meeting-1.html` and `preview/meeting-2.html` are private proof pages. They are synthetic, not factually approved meeting coverage. The fixture renderer does not test real PDF rasterization or actual transcription performance.

The test suite additionally exercises allowance limits, persistent unreadable allowance, recovery, retry exhaustion, notification delivery recovery, baseline failures and archive suppression, delayed older sources, existing-pilot adoption, ambiguity, media cleanup, interrupted processing, and process-lock overlap/termination.

## Later activation checks

Do not run the real daily command or register its task as part of the offline rehearsal. Before activation, review the acceptance report, choose the coverage start date and existing preview, confirm source database and installed Windows/WSL dependencies, and inspect the installer dry run. Activation and actual failure-email receipt are separate checks. The scheduled task requires the user to be signed in and an Eastern Windows timezone.

`scripts/install_kp_daily_task.ps1` without `-Register` prints the task configuration only. Its `-Register` switch activates a separate 08:00 daily/logon task. The private digest task must retain its own identity and schedule. The daily command uses persistent completed-day tracking, one retry on the next due day, a shared process-held writer lock, and a JSON operator report at `kp-daily-report.json` in the selected output directory.

The four-hour recording limit and acquisition/transcription timeouts remain provisional. Real acquisition and transcription timings, mailbox delivery, live activation, and public release are not established by synthetic acceptance. Narrow-screen QA remains deferred.
