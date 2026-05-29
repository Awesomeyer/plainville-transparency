# Scheduled Run Verification - 2026-05-24

Scope: verify the normal 8:00 AM Windows Scheduled Task run after the hardened runner
alignment.

No scraper, summarizer, digest, alert, scheduler, deployment, or public-site behavior was
changed during this verification.

## Task Scheduler Result

Task Scheduler reported:

```text
LastRunTime: 2026-05-24 08:00:01
NextRunTime: 2026-05-25 08:00:00
LastTaskResult: 0
```

The task action still points at the external hardened runner:

```text
Execute: powershell.exe
Arguments: -NoProfile -ExecutionPolicy Bypass -File "C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1"
WorkingDirectory: C:\Users\wehme\Dev\system-security-check
```

## Application Evidence

`uv run python -m pipeline.status --json` reported:

- `ok=true`.
- `source_check_runs=64`.
- `missing_or_unclear=[]`.
- `unsummarized_documents=10`.
- Latest priority source-check run remains `20260523T080003`.

Direct DB query of recent source-check run groups:

```text
20260523T080003  rows=4
20260523T072103  rows=4
20260522T162616  rows=4
20260521T080005  rows=4
20260519T080007  rows=31
```

No `20260524...` source-check run exists.

## Interpretation

The Windows task wrapper exited with result `0`, but the pipeline did not record the
expected daily source-check evidence in `plainville.db`.

This is not a clean scheduled-run pass. It is a wrapper/task success with missing
application-level evidence. Because `pipeline.scheduler.run_job()` catches phase failures
and can still exit successfully, Task Scheduler result `0` alone is not sufficient proof
that the scrape/source-check phase completed.

## Current Health

Priority body health remains green from the prior successful run:

- King Philip School Committee: latest source-check run `20260523T080003`, success.
- Plainville School Committee: latest source-check run `20260523T080003`, success.
- Select Board: latest source-check run `20260523T080003`, success.
- Planning Board: latest source-check run `20260523T080003`, success.

Live Gemini generation is no longer merely theoretical: summaries were created on
2026-05-23 for the new Select Board and Planning Board documents using
`gemini-2.5-flash`.

## Next Step

Add durable runner logging, then re-run or wait for the next scheduled task and verify
both the Windows result and application evidence. The success bar should be:

- `LastTaskResult=0`.
- New `source_check_runs` rows with a current-date run id.
- Priority bodies healthy in that current run.
- Digest/email behavior confirmed separately by receipt or explicit dry-run/send logs.
