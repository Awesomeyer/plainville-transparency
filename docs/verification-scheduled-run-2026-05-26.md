# Scheduled Run Verification - 2026-05-26

Goal: record the latest May 26 scheduled-task verification output without overclaiming
that the ordinary 8:00 trigger is proven.

Command run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\wehme\Dev\plainville-transparency-v3\scripts\verify_scheduled_run.ps1' -ExpectedDate 20260526
```

## Result

The latest scheduled-task run is verified. This was the post-fix/manual scheduled-task
start at `08:20:37`, matching the fuller reconciliation artifact:

```text
docs/verification-automation-surface-reconciliation-2026-05-26.md
```

The ordinary 8:00 trigger still needs one natural next-day verification.

Task Scheduler:

```text
Task:             Plainville Transparency Daily
LastRunTime:      2026-05-26T08:20:37
NextRunTime:      2026-05-27T08:00:00
LastTaskResult:   0
Action:           powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1"
WorkingDirectory: C:\Users\wehme\Dev\system-security-check
```

Scheduled-run log:

```text
C:\Users\wehme\Dev\plainville-transparency-v3\logs\scheduled-run-20260526-082037.log
```

Log evidence:

```text
Has launch marker:      True
Has Python exit code:   True
Has Runner exit code:   True
Has exception block:    False
Python exit code:       0
Runner exit code:       0
```

Application evidence:

```text
source_check_runs:           76
latest source-check run id:  20260526T082038
has expected-date run id:    True
```

Log tail showed:

```text
Found 0 unsummarized document(s)
KP videos: recorded 21 item(s)
No unalerted KP Policy Subcommittee meetings in the next 7 days
Pipeline run complete (ok=True)
```

## Behavior Preserved

- No manual live scheduler run was started.
- No Task Scheduler configuration was changed.
- No secrets or environment settings were changed.
- The run used the hardened external runner under `system-security-check`.

## Meaning

The external-runner fix is proven by a successful scheduled-task start after the fix.

The next automation trust check is the next ordinary 8:00 AM trigger.

The remaining product-loop gaps are:

```text
1. Let the next ordinary 8:00 AM trigger run naturally, then verify it with scripts\verify_scheduled_run.ps1.
2. Review the next real weekly digest email and confirm it contains only King Philip School Committee, Plainville School Committee, and Select Board items.
```
