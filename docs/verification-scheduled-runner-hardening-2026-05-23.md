# Scheduled Runner Hardening Verification - 2026-05-23

Scope: align the repo's Windows runner documentation with the hardened scheduled-task
pattern verified on 2026-05-23.

No scraper, summarizer, digest, alert, scheduler, deployment, or public-site behavior was
changed.

## Background

The 2026-05-22 Windows Scheduled Task returned `LastTaskResult=2` after Windows
Application Control blocked the repo-local `.venv` Python entrypoint used through
`uv run python`.

The hardened pattern avoids repo-local virtualenv executables for unattended execution:

- Scheduled Task executable: `powershell.exe`.
- Python executable:
  `C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe`.
- Runtime import path: repo root plus `.venv\Lib\site-packages` on `PYTHONPATH`.
- Scheduler command: `python -m pipeline.scheduler --run-now`.

## Current Task Evidence

Task Scheduler action inspected on 2026-05-23:

```text
Execute: powershell.exe
Arguments: -NoProfile -ExecutionPolicy Bypass -File "C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1"
WorkingDirectory: C:\Users\wehme\Dev\system-security-check
```

Task Scheduler state inspected on 2026-05-23:

```text
LastRunTime: 2026-05-23 07:20:54
NextRunTime: 2026-05-23 08:00:00
LastTaskResult: 0
```

`pipeline.status --json` reports:

- `ok=true`.
- `source_check_runs=60`.
- `missing_or_unclear=[]`.
- `unsummarized_documents=10`.
- Latest priority source-check run: `20260523T072103`.
- King Philip School Committee, Plainville School Committee, Select Board, and Planning
  Board all have successful source-check rows in that run.

## Repo Alignment

The repo-local `scripts/run_pipeline.ps1` now follows the same trusted-Python pattern so
future installs from this repo do not regress to unattended `uv run` execution.

The current Windows Scheduled Task still points at the external runner under
`C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1`.
That is acceptable for the current verified task. A future task reinstall from this repo
should use the hardened repo runner.

## Repo Verification

Commands run after repo alignment:

```powershell
uv run python -m unittest discover -s tests
uv run ruff check .
.\scripts\run_pipeline.ps1 -WhatIfRun
```

Results:

- 63 tests passed.
- Ruff passed.
- Runner preview resolved:
  - repo root: `C:\Users\wehme\Dev\plainville-transparency-v3`.
  - trusted Python:
    `C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe`.
  - `PYTHONPATH`: repo root plus `.venv\Lib\site-packages`.
  - arguments: `-m pipeline.scheduler --run-now`.

## Remaining Verification

The manual scheduled-task verification run succeeded. The next ordinary verification
point is the next real 8:00 AM scheduled run after this artifact.
