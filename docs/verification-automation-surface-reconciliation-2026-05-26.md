# Automation Surface Reconciliation - 2026-05-26

Scope: reconcile the Plainville daily automation surfaces after the 8:00 AM Windows
Scheduled Task failed with exit code `12` while a Claude Code Routine-style run succeeded
around 8:07 AM.

No scraper, digest, alert, summarization, Wrentham, or Phase 1 configuration behavior was
changed.

## Surfaces Found

### Authoritative Path

The authoritative unattended path should be:

```text
Windows Scheduled Task: Plainville Transparency Daily
```

Active task action:

```text
Execute:          powershell.exe
Arguments:        -NoProfile -ExecutionPolicy Bypass -File "C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1"
WorkingDirectory: C:\Users\wehme\Dev\system-security-check
```

The task preserves the hardened boundary: trusted Python outside the repo, repo root plus
`.venv\Lib\site-packages` on `PYTHONPATH`, and `python -m pipeline.scheduler --run-now`.

### Redundant Surface

Application evidence shows a successful run at about 8:07:

```text
run_id: 20260526T080754
rows:   4
status: all success
```

That run advanced the database independently of the failed 8:00 Windows Task. Treat this
as a redundant routine surface unless it is changed to verification-only.

Recommendation: keep Windows Task Scheduler as authoritative and disable or re-scope the
Claude Code Routine if it is running `pipeline.scheduler --run-now`. It should not remain
a second daily pipeline executor once the Windows task is trusted again.

## Root Cause

The 8:00 Windows run failed with `LastTaskResult=12`.

Log:

```text
logs\scheduled-run-20260526-080002.log
```

The log showed:

```text
Python launch or execution threw an exception
Exception type: System.Management.Automation.RemoteException
Exception message: 2026-05-26 08:00:05 INFO __main__ ... Pipeline run starting
Python exit code: <not captured>
Runner exit code: 12
```

The Python process was not actually failing at that point. Normal Python logging on stderr
was being merged into PowerShell output and converted into a terminating wrapper
exception because `$ErrorActionPreference = "Stop"`.

## Fix

Changed:

```text
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1
```

The runner now launches Python through `System.Diagnostics.ProcessStartInfo` with:

- `UseShellExecute = false`
- redirected stdout
- redirected stderr
- explicit process exit-code capture

This keeps normal Python stderr logging as captured log data instead of a PowerShell
exception.

The runner also supports:

```powershell
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1 -SelfTestStderr
```

Self-test logs use:

```text
logs\scheduled-run-selftest-YYYYMMDD-HHMMSS.log
```

They do not pollute the real scheduled-run log pattern.

## Verification

PowerShell parse check:

```text
parse-ok
```

Safe preview:

```powershell
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1 -WhatIfRun
```

Confirmed:

```text
Trusted Python: C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe
PYTHONPATH: C:\Users\wehme\Dev\plainville-transparency-v3;C:\Users\wehme\Dev\plainville-transparency-v3\.venv\Lib\site-packages
Arguments: -m pipeline.scheduler --run-now
```

Stderr self-test:

```text
self-test-exit=0
Python exit code: 0
Runner exit code: 0
```

Manual start of the existing Windows Scheduled Task after the fix:

```text
LastRunTime:    2026-05-26 08:20:37
LastTaskResult: 0
NextRunTime:    2026-05-27 08:00:00
```

Matching log:

```text
logs\scheduled-run-20260526-082037.log
```

The log captured:

- Python stdout
- Python stderr, including normal scheduler logging
- `Python exit code: 0`
- `Runner exit code: 0`
- no exception block

Read-only verifier:

```powershell
scripts\verify_scheduled_run.ps1
```

Result:

```text
task last result zero:           True
log found for expected date:     True
log has final markers:           True
source_check run for date:       True
```

Database evidence:

```text
source_check_runs: 76
latest run_id:    20260526T082038
rows:             4
success_rows:     4
non_success_rows: 0
```

Latest priority rows:

```text
King Philip School Committee  success
Plainville School Committee   success
Planning Board                success
Select Board                  success
```

`pipeline.status --json`:

```text
ok=true
source_check_runs=76
latest priority run_id=20260526T082038
```

## Decision

Keep Windows Task Scheduler as the authoritative scheduled execution path.

Do not treat the Claude Code Routine as authoritative if it is running the pipeline. Either
disable it or change it to verification-only after confirming where that routine is
configured.

## Remaining Gap

Tomorrow's ordinary 8:00 AM run should be allowed to run naturally and then verified with:

```powershell
.\scripts\verify_scheduled_run.ps1
```

That check should show:

- `LastTaskResult=0`
- a new `scheduled-run-20260527-0800*.log`
- `Python exit code: 0`
- `Runner exit code: 0`
- fresh `20260527...` source-check evidence
