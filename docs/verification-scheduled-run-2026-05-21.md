# Scheduled Run Verification - 2026-05-21

## Update: Post-8:00 AM Verification

Verification was rerun after the configured 2026-05-21 8:00 AM Windows Scheduled Task.

### Commands

```powershell
Get-ScheduledTask -TaskName 'Plainville Transparency Daily' |
  Get-ScheduledTaskInfo |
  Select-Object LastRunTime,NextRunTime,LastTaskResult

uv run python -m pipeline.status --json
uv run python -c "<source_check_runs count/latest/priority query>"
uv run python -c "<unsummarized documents by body query>"
```

### Findings

- Windows Task Scheduler reports:
  - `LastRunTime`: `2026-05-21 08:00:02`
  - `NextRunTime`: `2026-05-22 08:00:00`
  - `LastTaskResult`: `0`
- `source_check_runs` increased from the prior baseline `48` to `52`.
- Latest source-check `run_id` advanced from `20260519T080007` to `20260521T080005`.
- Latest priority body source checks are all successful in run `20260521T080005`:
  - King Philip School Committee: success; `documents_found=2`, `documents_inserted=0`,
    `documents_skipped=2`, `errors_count=0`, latest document date `2026-05-14`.
  - Plainville School Committee: success; `documents_found=1`, `documents_inserted=0`,
    `documents_skipped=2`, `errors_count=0`, latest document date `2026-05-14`.
  - Select Board: success; `documents_found=1`, `documents_inserted=0`,
    `documents_skipped=1`, `errors_count=0`, latest document date `2026-05-18`.
  - Planning Board: success; `documents_found=1`, `documents_inserted=0`,
    `documents_skipped=1`, `errors_count=0`, latest document date `2026-06-01`.
- `uv run python -m pipeline.status --json` reports:
  - `ok=true`
  - `source_check_runs=52`
  - `unsummarized_documents=10`
  - `summaries_created_past_7_days=26`
  - `missing_or_unclear=[]`
- The 10 unsummarized documents remain only non-priority leftovers:
  - Board of Registrars
  - Bristol County Public Health Preparedness Coalition
  - Community Preservation Committee
  - Finance Committee
  - KP Regional Town Administrators/Managers
  - Norfolk County Commissioners
  - North Attleborough Plainville Health Group
  - Open Space & Recreation Committee
  - Taxation Aid Committee
  - Town Clerk & Board of Registrars
- Priority unsummarized count is zero for:
  - King Philip School Committee
  - Plainville School Committee
  - Select Board
  - Planning Board

### Updated Conclusion

The 2026-05-21 8:00 AM scheduled run happened after the source-check consistency pass and
completed successfully. The scheduler produced fresh source-check evidence for all four
priority bodies, and priority body health remains good. The durable next step changes from
"wait for the next scheduled run" to verifying the remaining product loop: digest dry-run,
KP alert dry-run, summarization behavior, and local site rendering.

## Scope

Verify whether the latest Windows Scheduled Task run happened after the 2026-05-20
source-check consistency and priority-only scheduler pass.

No behavior changes were made in this verification pass.

## Local Time

Verification was run at approximately `2026-05-21 06:19 -04:00`, before the configured
8:00 AM daily task for 2026-05-21.

## Commands

```powershell
uv run python -m pipeline.status --json
uv run python -c "<source_check_runs latest rows query>"
Get-ScheduledTask -TaskName "Plainville Transparency Daily" |
  Get-ScheduledTaskInfo |
  Select-Object LastRunTime,NextRunTime,LastTaskResult
```

## Findings

- `source_check_runs` count is still `48`.
- Latest `source_check_runs` rows are still from run id `20260519T080007`.
- Priority body latest source checks remain successful:
  - King Philip School Committee: success, latest document date `2026-05-14`.
  - Plainville School Committee: success, latest document date `2026-05-14`.
  - Select Board: success, latest document date `2026-05-18`.
  - Planning Board: success, latest document date `2026-06-01`.
- `pipeline.status --json` reports `ok=true` and no active `missing_or_unclear` items.
- Total `unsummarized_documents` remains `10`; these are non-priority leftovers from the
  earlier broad CivicPlus run.
- Windows Task Scheduler reports:
  - `LastRunTime`: `2026-05-20 08:00:02`
  - `NextRunTime`: `2026-05-21 08:00:00`
  - `LastTaskResult`: `2`

## Conclusion

The latest scheduled run did **not** happen after the source-check consistency pass. The
last recorded scheduled task run was on 2026-05-20 at 8:00 AM, before the evening
source-check/scheduler changes. Because this check happened before 8:00 AM on 2026-05-21,
the next valid verification point is after the 2026-05-21 8:00 AM scheduled run.

No vault update was made from this artifact because project status did not advance; the
expected next action remains to verify the next post-change scheduled run.
