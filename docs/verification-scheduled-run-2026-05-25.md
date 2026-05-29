# Scheduled Run Verification - 2026-05-25

Scope: verify the May 25, 2026 8:00 AM Windows Scheduled Task after external runner
logging was added.

No scraper, summarizer, digest, alert, scheduler, deployment, or public-site behavior was
changed. No email or alert was sent. No live Gemini command was run.

## Result

The May 25 scheduled run is **not cleanly verified**.

Task Scheduler shows that the task fired, but it returned failure:

```text
LastRunTime:    2026-05-25 08:00:01
NextRunTime:    2026-05-26 08:00:00
LastTaskResult: 1
```

The active task action remained unchanged:

```text
Execute:          powershell.exe
Arguments:        -NoProfile -ExecutionPolicy Bypass -File "C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1"
WorkingDirectory: C:\Users\wehme\Dev\system-security-check
```

## Runner Log Evidence

A repo-level scheduled-run log exists:

```text
logs\scheduled-run-20260525-080001.log
```

The log proves the external runner started and reached the Python launch boundary:

```text
2026-05-25T08:00:01.9508654-04:00 Starting Plainville scheduled runner
2026-05-25T08:00:01.9548397-04:00 RepoRoot: C:\Users\wehme\Dev\plainville-transparency-v3
2026-05-25T08:00:01.9558438-04:00 TrustedPython: C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12.13-windows-x86_64-none\python.exe
2026-05-25T08:00:01.9558438-04:00 PYTHONPATH: C:\Users\wehme\Dev\plainville-transparency-v3;C:\Users\wehme\Dev\plainville-transparency-v3\.venv\Lib\site-packages
2026-05-25T08:00:01.9578712-04:00 Arguments: -m pipeline.scheduler --run-now
```

The log does **not** include scheduler output or `Python exit code`.

## Database Evidence

`source_check_runs` did not advance.

```text
source_check_runs: 64
latest run_id:    20260523T080003
20260525 run_id:  absent
```

Latest priority rows remain the successful May 23 rows:

```text
Plainville School Committee   20260523T080003 success
Select Board                  20260523T080003 success
Planning Board                20260523T080003 success
King Philip School Committee  20260523T080003 success
```

This means priority checks are healthy as of the last successful application run, but they
were not refreshed by the May 25 scheduled task.

## Status Command

Command:

```powershell
uv run python -m pipeline.status --json
```

Result:

```text
ok=true
source_check_runs=64
missing_or_unclear=[]
```

Important nuance: `pipeline.status --json` is green because the latest recorded source
checks are still successful. It does not prove that today's scheduled run completed.

## Digest Evidence

No May 25 digest/send log evidence was found in the repo logs. The only current digest
scope evidence remains the May 24 dry-run preview:

```text
tmp\digest-designated-three-preview.html
```

That preview includes only:

- King Philip School Committee
- Plainville School Committee
- Select Board

It does not include Planning Board or other non-designated boards.

The remaining product-loop gap is still receipt-level evidence for the real weekly
digest/email path.

## Assessment

The durable runner logging partially fixed the observability gap:

- Before: Task Scheduler could return success/failure without repo-local evidence.
- Now: the repo has a timestamped log proving the external runner started and reached the
  Python launch boundary.

The gap is not fully closed:

- The runner log did not capture the native Python invocation failure.
- The log did not record a Python exit code.
- No application-level source-check rows were recorded.

## Next Boundary

The next safe implementation boundary should be:

```text
external-runner failure capture hardening
```

Likely goal: make `plainville_scheduled_runner.ps1` robustly record exceptions and native
process launch failures around the Python invocation, then return the real failure code
or a clear runner failure code.

Do not treat the May 25 run as a successful scheduled application run.
