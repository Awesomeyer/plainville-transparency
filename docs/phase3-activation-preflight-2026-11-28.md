# King Philip daily activation preflight — November 28, 2026

Prepared after the accepted local implementation and independent review. Greg selected November 28, 2026 as the coverage start date. Activation and a real failure-email delivery check have not been performed.

## Configuration

- Task: `King Philip Meeting Pages`, separate from the private digest.
- Schedule: 08:00 Eastern daily, current-user logon catch-up, signed-in Windows account, `StartWhenAvailable`, overlapping instances ignored plus shared writer lock.
- Preview: `tmp/direct-publication-preview/phase1-real-kp-20261125`.
- Source database: `tmp/phase1-real-kp-source.db`. This is the source path already bound in the approved preview's `pilot.json`; using `plainville.db` would conflict with that binding. The daily workflow imports into the preview's `pilot.db`.
- Coverage start: `2026-11-28`; preserve the existing selected pilot ID 1 and October 19 recording coverage.
- Operational email: existing configured private digest recipient, via the existing SMTP helper. Configuration validated without printing values or sending mail.

## Checks observed

- Approved snapshot and retained full transcript loaded: October 19, 2,412 segments.
- Bound source database exists; dedicated preview retains its existing identity.
- Bundled FFmpeg 7.1 executes successfully.
- Installed Ubuntu WSL Python imports `faster_whisper` and `av`. The sandbox denied the first WSL probe; the same import check passed outside the sandbox. No transcription was requested.
- Local model file exists. This preflight did not load the model or benchmark actual recording acquisition/transcription.
- Installer dry run passed with Eastern timezone and `registered=false` using the bound source path.
- Read-only Task Scheduler query found no task named `King Philip Meeting Pages`.
- Consistent SQLite backups of both source and pilot databases, plus pilot settings and current meeting snapshot/HTML, saved under `tmp/phase3-activation-backups/20261128-121112`. Original retained source/transcript/run artifacts remain in place. No production database was modified.

## Prepared activation command

From the project root:

```powershell
.\scripts\install_kp_daily_task.ps1 `
  -SourceDb "$PWD\tmp\phase1-real-kp-source.db" `
  -OutputDirectory "$PWD\tmp\direct-publication-preview\phase1-real-kp-20261125" `
  -StartDate '2026-11-28' `
  -Register
```

Registration enables future discovery, real recording processing, Terra jobs under the approved reserve, local snapshot updates, and operational failure emails. It does not publicly deploy the site. The task may execute on the next scheduled/logon trigger; an immediate run would need to be explicitly included in activation scope.

After authorized registration, inspect the installed action/triggers/settings and verify an ordinary run. A separate real email test should call the existing failure-email helper with a clearly marked test message, without injecting a failure into the production processing state. Successful SMTP submission is not proof of mailbox receipt; Greg must confirm receipt.

## Approved activation result

Greg explicitly approved registration and the marked test email on November 28. The installer
returned `registered=true`. A fresh Task Scheduler query confirmed Ready, the expected action
and bound source/preview paths, a daily 08:00 Eastern trigger and a current-user logon trigger,
`StartWhenAvailable=true`, `MultipleInstances=IgnoreNew`, and interactive logon.
The next scheduled run is November 29, 2026 at 08:00 Eastern. The last-result value was
267011 (task has not yet run). No immediate processing run was requested or started.

The existing failure-email helper successfully submitted one message containing a clearly
marked TEST ONLY notice to the configured recipient. No processing failure was injected.
SMTP submission succeeded. Greg confirmed mailbox receipt on November 28, 2026.

Next: inspect the first scheduled run and its
`kp-daily-report.json`. Registration is verified; successful unattended processing is not yet
observed. Public release and narrow-screen QA remain separate.
