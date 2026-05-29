# External Runner Failure Capture Verification - 2026-05-25

Scope: make scheduled-run failures diagnosable by hardening the active external Windows
Scheduled Task runner.

File changed:

```text
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1
```

No Windows Scheduled Task configuration was changed. No live scheduler run was started.
No email, alert, digest send, Gemini call, scraper behavior, summarizer behavior,
deployment, or public-site behavior was changed.

## What Changed

The external runner now records explicit failure evidence for these cases:

- trusted Python path is missing
- project `.venv\Lib\site-packages` is missing
- native Python launch or execution throws before `$LASTEXITCODE` is available
- Python exits normally with success or failure

The runner now writes final markers to the scheduled-run log:

```text
Python exit code: <code>
Runner exit code: <code>
```

For native launch/execution exceptions, it writes:

```text
Python launch or execution threw an exception
Exception type: ...
Exception message: ...
Script stack trace: ...
Python exit code: <not captured>
Runner exit code: 12
```

Specific runner-level failure codes:

```text
10 = trusted Python missing
11 = project site-packages missing
12 = Python launch/execution exception before exit code capture
```

Normal Python process exits still preserve and return the Python exit code.

## Behavior Preserved

The active scheduled task action remains:

```text
Execute:          powershell.exe
Arguments:        -NoProfile -ExecutionPolicy Bypass -File "C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1"
WorkingDirectory: C:\Users\wehme\Dev\system-security-check
```

The runner still uses:

```text
Trusted Python: C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe
PYTHONPATH:     C:\Users\wehme\Dev\plainville-transparency-v3;C:\Users\wehme\Dev\plainville-transparency-v3\.venv\Lib\site-packages
Arguments:      -m pipeline.scheduler --run-now
Log path:       C:\Users\wehme\Dev\plainville-transparency-v3\logs\scheduled-run-YYYYMMDD-HHMMSS.log
```

## Verification

Safe preview command:

```powershell
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1 -WhatIfRun
```

Result:

```text
Would run from C:\Users\wehme\Dev\plainville-transparency-v3
Trusted Python: C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe
PYTHONPATH: C:\Users\wehme\Dev\plainville-transparency-v3;C:\Users\wehme\Dev\plainville-transparency-v3\.venv\Lib\site-packages
Arguments: -m pipeline.scheduler --run-now
Log path: C:\Users\wehme\Dev\plainville-transparency-v3\logs\scheduled-run-20260525-165108.log
```

Syntax parse check:

```text
parse-ok
```

## Next Scheduled-Run Verification

After the next 8:00 AM scheduled run, verify:

- Task Scheduler `LastRunTime`, `NextRunTime`, and `LastTaskResult`.
- A new `logs\scheduled-run-*.log` exists.
- The log includes `Launching Python process`.
- The log includes either scheduler stdout/stderr plus `Python exit code` and `Runner exit code`,
  or a runner-level exception block with `Runner exit code: 12`.
- `source_check_runs` advanced with a current-date run id if Python reached the scheduler successfully.
- Priority source-check rows are refreshed and successful if the scheduler completed.

If the scheduled run still fails, the new log should identify whether the failure is:

- Windows/native Python launch failure
- scheduler/app failure surfaced through Python exit code
- missing trusted interpreter/site-packages
