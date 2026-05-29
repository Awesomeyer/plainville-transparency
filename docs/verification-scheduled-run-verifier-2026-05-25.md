# Scheduled Run Verifier - 2026-05-25

Goal: make the next scheduled-run verification repeatable without manually stitching
together Task Scheduler state, runner logs, and database source-check evidence.

## Files Changed

```text
scripts/verify_scheduled_run.ps1
README.md
```

## What Changed

Added a read-only verifier command:

```powershell
.\scripts\verify_scheduled_run.ps1
```

For a specific date:

```powershell
.\scripts\verify_scheduled_run.ps1 -ExpectedDate 20260525
```

The verifier:

- reads `Plainville Transparency Daily` Task Scheduler state
- reports `LastRunTime`, `NextRunTime`, and `LastTaskResult`
- finds the latest `logs\scheduled-run-<date>*.log`
- checks for `Launching Python process`, `Python exit code`, `Runner exit code`, and runner exception markers
- runs read-only `uv run python -m pipeline.status --json`
- reports whether latest source-check run ids include the expected date

It does not run the scheduler, send email, call Gemini, fetch sources directly, change
Task Scheduler configuration, mutate the database, or change secrets.

## Verification Commands

```powershell
$tokens=$null; $errs=$null; $null = [System.Management.Automation.Language.Parser]::ParseFile('C:\Users\wehme\Dev\plainville-transparency-v3\scripts\verify_scheduled_run.ps1', [ref]$tokens, [ref]$errs); if ($errs.Count) { $errs | ForEach-Object { $_.Message }; exit 1 } else { 'parse-ok' }
uv run python -m unittest discover -s tests
uv run ruff check .
powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\wehme\Dev\plainville-transparency-v3\scripts\verify_scheduled_run.ps1' -ExpectedDate 20260525
```

Results:

```text
parse-ok
67 tests passed
Ruff: All checks passed
```

The verifier reproduced the known May 25 failed scheduled-run state:

```text
LastRunTime:      2026-05-25T08:00:01
NextRunTime:      2026-05-26T08:00:00
LastTaskResult:   1
Log:              logs\scheduled-run-20260525-080001.log
Has launch marker:      False
Has Python exit code:   False
Has Runner exit code:   False
source_check_runs:      64
latest run ids:         20260523T080003
has expected-date run id: False
```

## Behavior Intentionally Unchanged

- No live scheduler run was started.
- No email, digest, or alert was sent.
- No Gemini call was made.
- No source scraping/import/summarization behavior changed.
- No Task Scheduler configuration changed.
- No secrets or environment settings changed.

## Next Safest Step

After the next 8:00 AM scheduled run, run:

```powershell
.\scripts\verify_scheduled_run.ps1
```

Expected healthy evidence:

- Task Scheduler `LastTaskResult` is `0`
- a new same-date `logs\scheduled-run-*.log` exists
- the log includes `Python exit code` and `Runner exit code`
- latest source-check run ids include the current date
- priority source-check rows are successful if Python reached the scheduler
