# External Runner Logging Verification - 2026-05-24

Scope: update the active external Windows Scheduled Task runner to use the repo's
improved durable logging/status capture while preserving the existing trusted scheduled
task boundary.

No Windows Scheduled Task configuration was changed. No live pipeline run was started.
No email, alert, or Gemini call was made.

## File Changed

```text
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1
```

## Behavior Preserved

- Task Scheduler still launches `powershell.exe`.
- Task Scheduler still points to the external runner under `system-security-check`.
- The runner still uses trusted Python outside the repo:
  `C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe`.
- The runner still sets `PYTHONPATH` to repo root plus `.venv\Lib\site-packages`.
- The runner still runs `-m pipeline.scheduler --run-now`.
- The runner still exits with the Python process exit code.

## Behavior Added

The external runner now writes durable logs to:

```text
C:\Users\wehme\Dev\plainville-transparency-v3\logs\scheduled-run-YYYYMMDD-HHMMSS.log
```

The log captures:

- start marker
- repo root
- trusted Python path
- `PYTHONPATH`
- scheduler arguments
- Python stdout/stderr
- Python exit code

## Verification

Command:

```powershell
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1 -WhatIfRun
```

Output confirmed:

```text
Would run from C:\Users\wehme\Dev\plainville-transparency-v3
Trusted Python: C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe
PYTHONPATH: C:\Users\wehme\Dev\plainville-transparency-v3;C:\Users\wehme\Dev\plainville-transparency-v3\.venv\Lib\site-packages
Arguments: -m pipeline.scheduler --run-now
Log path: C:\Users\wehme\Dev\plainville-transparency-v3\logs\scheduled-run-20260524-095624.log
```

Task action inspected after the change:

```text
Execute: powershell.exe
Arguments: -NoProfile -ExecutionPolicy Bypass -File "C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1"
WorkingDirectory: C:\Users\wehme\Dev\system-security-check
```

## Next Verification

After the next 8:00 AM scheduled run, verify:

- Task Scheduler `LastRunTime`, `NextRunTime`, and `LastTaskResult`.
- A new repo log file exists under `logs\scheduled-run-*.log`.
- The log contains scheduler output and `Python exit code`.
- `source_check_runs` advanced with a current-date run id.
- priority source-check rows are healthy for the current run.
- digest/email behavior is confirmed separately by receipt or explicit logs.
