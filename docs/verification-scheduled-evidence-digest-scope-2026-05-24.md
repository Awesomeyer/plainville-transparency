# Scheduled Evidence And Digest Scope Verification - 2026-05-24

Scope: diagnosis-first implementation slice for the May 24 scheduled-run mismatch and
Sunday digest scope bug.

No live Gemini calls were run. No emails or alerts were sent. The Windows Scheduled Task
configuration was not changed. The external runner under
`C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1` was
not changed.

## Problems Confirmed

### Scheduled Task Success Without App Evidence

Task Scheduler reported `LastTaskResult=0` for `2026-05-24 08:00:01`, but
`source_check_runs` stayed at `64` and no `20260524...` run exists.

Root cause in repo behavior:

- Task Scheduler only sees the Python process exit code.
- `pipeline.scheduler.run_job()` caught phase exceptions and did not surface scrape or
  source-check evidence failures to the process exit code.
- The existing runner did not leave durable per-run logs in the repo.

### Digest Included Non-Designated Boards

`pipeline.digest.build_weekly_digest_preview()` selected every summary created in the
past seven days, regardless of body.

Before the fix, digest dry-run included `29` summaries across many bodies.

## Changes

### Scheduler Run Status

`pipeline.scheduler.run_job()` now returns `SchedulerRunStatus` with:

- `failed_phases`
- `source_check_count`
- `missing_source_check_bodies`
- `failed_source_check_bodies`
- `email_config_missing`
- `ok`
- `exit_code`

For `--run-now`, the CLI exits with that status code. Scrape failures, missing expected
source-check body evidence, failed source-check body evidence, summarize failures, video
discovery failures, and alert/digest exceptions now make the process exit non-zero.

The expected source-check bodies remain the current scheduler trial bodies:

- King Philip School Committee
- Plainville School Committee
- Select Board
- Planning Board

Planning Board source checks were intentionally not changed in this phase. The narrow
user-facing output fix is digest scope.

### Digest Scope

Weekly digest summaries are now limited to the designated three:

- King Philip School Committee
- Plainville School Committee
- Select Board

KP meeting videos remain eligible for the digest through the existing KP-only video path.

### Repo Runner Logging

`scripts/run_pipeline.ps1` now writes logs to:

```text
logs\scheduled-run-YYYYMMDD-HHMMSS.log
```

The log records:

- repo root
- trusted Python path
- `PYTHONPATH`
- scheduler arguments
- Python output
- Python exit code

Important: the active Windows Scheduled Task currently points to:

```text
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1
```

Tomorrow's scheduled run will not use the repo runner logging/status behavior unless the
external runner is updated or the task is changed to point at the repo runner. That change
was intentionally left for a separate approval gate.

## Files Changed

- `pipeline/digest.py`
- `pipeline/scheduler.py`
- `scripts/run_pipeline.ps1`
- `tests/test_digest.py`
- `tests/test_source_checks.py`
- `README.md`

## Verification Commands

```powershell
uv run python -m unittest discover -s tests
uv run ruff check .
uv run python -m pipeline.status --json
uv run python -m pipeline.digest --digest-only --dry-run --preview-html tmp\digest-designated-three-preview.html
.\scripts\run_pipeline.ps1 -WhatIfRun
```

Results:

- 67 tests passed.
- Ruff passed.
- `pipeline.status --json` reported `ok=true`, `source_check_runs=64`, and
  `missing_or_unclear=[]`.
- Digest dry-run produced `6` summaries and `0` videos.
- Digest preview included only:
  - King Philip School Committee
  - Plainville School Committee
  - Select Board
- Digest preview did not include Planning Board, Conservation Commission, Board of Health,
  or Norfolk County bodies.
- Runner `-WhatIfRun` showed the expected trusted Python path, `PYTHONPATH`, scheduler
  arguments, and repo log path.

`git status --short` was not available because Git reported dubious ownership for this
repo. Global Git config was not changed.

## Next Scheduled-Run Verification

Before the next scheduled run can use the new repo logging/status behavior, approve one
of these external-runner follow-ups:

1. Update
   `C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1`
   to match the repo runner's logging and exit-code handling.
2. Or change the Windows Scheduled Task action to point at the repo
   `scripts\run_pipeline.ps1`.

After that approved change, verify:

- Task Scheduler `LastTaskResult`.
- New `source_check_runs` rows with the current date run id.
- Priority body source-check health for the current run.
- Log file under either the repo `logs\` directory or the approved external-runner log
  location.
- Digest/email behavior separately, by receipt or explicit logs.
