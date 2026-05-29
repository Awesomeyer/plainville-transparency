# Runner Repair Verification - 2026-05-22

Scope: diagnose and repair the local runner environment after the 2026-05-22 Windows
Scheduled Task returned `LastTaskResult=2` and no new scheduled `source_check_runs` rows
were recorded.

No scraper, summarizer, digest, alert, scheduler, deployment, or public-site behavior was
changed.

## Failure

- Windows Task Scheduler reported:
  - `LastRunTime`: `2026-05-22 08:00:02`
  - `NextRunTime`: `2026-05-23 08:00:00`
  - `LastTaskResult`: `2`
- The database had no `20260522...` scheduled source-check run after the task.
- Manual `uv run python -m pipeline.status` initially failed with:
  - `Failed to spawn: python`
  - `An Application Control policy has blocked this file. (os error 4551)`
- The venv was also held open by `uvicorn.exe`, blocking the first rename attempt.

## Repair

- Stopped the stray `uvicorn` process.
- Renamed the blocked `.venv` to `.venv-old`.
- Ran `uv sync`, which created a fresh `.venv`.
- The uv user cache still could not be renamed due to access denied, but `uv sync`
  completed successfully and installed the project dependencies.

## Verification

After rebuilding `.venv`:

```powershell
uv run python -m pipeline.status
uv run python -m pipeline.source_check
```

Results:

- `uv run python -m pipeline.status` runs successfully again.
- `uv run python -m pipeline.source_check` completed successfully in evidence-only
  `dry_run` mode.
- `source_check_runs` increased from `52` to `56`.
- Latest manual source-check run id: `20260522T162616`.
- Priority body source checks in that run:
  - Plainville School Committee: success, `documents_found=1`, latest `2026-05-14`.
  - King Philip School Committee: success, `documents_found=2`, latest `2026-05-14`.
  - Select Board: success, `documents_found=1`, latest `2026-05-26`.
  - Planning Board: success, `documents_found=2`, latest `2026-06-15`.

## Current State

The Python/uv runner works manually again, and priority source verification is healthy.
The 2026-05-22 scheduled task failure remains recorded in Task Scheduler until the next
task run or a deliberate manual scheduled-task run. The next verification point is the
2026-05-23 8:00 AM scheduled task, unless we intentionally run the scheduled task sooner.
