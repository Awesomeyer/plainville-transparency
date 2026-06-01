# Automation Architecture Rethink - 2026-05-31

Scope: architecture/design review of how the Plainville Transparency v3.5 daily
civic pipeline should be triggered. Not implementation. No live scheduler run,
no email, no Gemini, no Task Scheduler changes, no Git commits.

External success condition:

```text
Every day, the civic pipeline runs once, writes application-level evidence
(source_check_runs advances with a current-date run id and priority bodies
succeed), and Greg can trust it happened without remembering commands.
```

Everything else in this note serves that condition.

## Current Failure Timeline

```text
2026-05-21  Windows Task LastTaskResult=0, source_check_runs 48 -> 52       PASS
2026-05-22  LastTaskResult=2, blocked repo-local .venv python                FAIL
2026-05-23  Hardened runner, manual task start LastTaskResult=0,
            source_check_runs 56 -> 60                                       PASS (manual)
2026-05-24  LastTaskResult=0 but no 20260524 source-check run recorded       FAIL (wrapper success / no evidence)
2026-05-25  LastTaskResult=1, runner started but no Python/runner exit
            markers, no 20260525 run id                                      FAIL
2026-05-26  Ordinary 08:00 LastTaskResult=12 (PowerShell stderr-as-exception);
            duplicate routine ran 08:07 successfully; manual 08:20 PASS      FAIL ordinary / fix landed
2026-05-30  Ordinary run missed entirely. LastTaskResult=3221225786
            (0xC000013A STATUS_CONTROL_C_EXIT), NumberOfMissedRuns=1.
            Reliability policy patched: WakeToRun, AllowStartIfOnBatteries,
            DontStopIfGoingOnBatteries, StartWhenAvailable                   MISSED
2026-05-31  Ordinary 08:00 launched, wrote application evidence
            (source_check_runs advanced, run id 20260531T080008,
            four priority bodies success), but LastTaskResult=3221225786
            and the wrapper log stops after "Launching Python process"
            with no final Python/runner exit markers                         FAIL (wrapper) / PASS (application)
```

Pattern: the application work is increasingly succeeding while the Windows
wrapper layer keeps producing different non-zero exit modes. 3221225786 is
`STATUS_CONTROL_C_EXIT` (process terminated by control event, session
disconnect, or session lifetime change). On a Windows laptop with sleep, lid
events, and session locks around 8:00 AM, this is consistent with the
PowerShell wrapper being killed by a control event mid-run while the child
Python process continues long enough to commit application evidence.

## Reframe: What "Daily Automation Is Trustworthy" Actually Means

We have been conflating two different signals:

```text
Signal A - Wrapper completed cleanly:
  Task Scheduler LastTaskResult == 0
  Runner log contains "Python exit code: 0" and "Runner exit code: 0"

Signal B - Pipeline actually did the work:
  source_check_runs has a current-date run_id
  All four priority bodies recorded success in that run
  pipeline.status --json ok=true and reflects today
```

For the product goal, Signal B is the real success condition. Signal A is
instrumentation. The 2026-05-31 result shows Signal A failing while Signal B
passes. Holding Civic Radar Phase 2 indefinitely until Signal A is clean,
when Signal B already proves the pipeline ran, is the wrong gate.

This does not mean ignoring the wrapper failure. It means application-level
evidence is the trust gate, and the wrapper failure becomes a separate
robustness issue to track.

## Architecture Options Compared

Each option is evaluated against: reliability on a sleeping laptop, fit with
local SQLite plus local Gmail/Gemini credentials, complexity, blast radius
when something goes wrong, and how clearly it produces durable evidence.

### Option 1 - Keep Windows Task Scheduler, fix further

Status quo plus more wrapper hardening (e.g. swap PowerShell wrapper for a
small compiled or `pythonw.exe` direct launch, or have Task Scheduler launch
Python directly with arguments).

Pros: no architectural change, already wired to trusted Python, reliability
policy now allows wake/battery. The 2026-05-31 run proves the pipeline can
finish even under wrapper duress.

Cons: still vulnerable to session-state transitions on a laptop. Wrapper
exit markers will keep diverging from application evidence whenever a
control event hits at the wrong moment. Adds more instrumentation debt.

Effort: low to medium. Reversibility: high.

### Option 2 - Replace Windows Task Scheduler with an always-on local service

Run an APScheduler (or similar) Python process as a Windows Service, or
register it with NSSM, so the pipeline trigger lives inside Python.

Pros: avoids PowerShell wrapper class of failure entirely. Same-process
exit codes. Easy to log.

Cons: Windows still sleeps the laptop. A service does not wake the machine.
Adds a long-running process that needs its own restart/health logic. Larger
new surface than the problem warrants.

Effort: medium to high. Reversibility: medium.

### Option 3 - User-login startup agent with a due-run check

A small script registered to run at user logon (or via a Task Scheduler
"At log on" trigger). On run, it consults source_check_runs and the
scheduled-run log directory. If there is no successful run for today, it
runs the pipeline once and writes evidence. If today is already covered,
it exits.

Pros: naturally tolerates sleep, lid-closed, hibernate, weekends, and
"laptop was off until 9:30 AM" cases. Idempotent by construction. No
new long-running process. Works alongside the 8:00 AM task without
duplicating runs because the due-run check sees the morning's evidence.

Cons: the run can happen at a non-fixed time of day, so the "Sunday
digest at 8 AM" assumption needs to become "digest after first successful
run of the day." Greg's session lifetime affects timing.

Effort: low. Reversibility: high.

### Option 4 - File-based "next due run" launcher

A lightweight launcher (PowerShell, Python, or shortcut) that Greg, or a
near-zero-friction trigger such as Cowork on session start, can press.
It checks the same due-run state and runs the pipeline if needed.

Pros: makes the pipeline observable and replayable. Useful as a manual
safety net regardless of which automated trigger wins.

Cons: by itself, requires Greg to remember. Only useful in combination
with another trigger.

Effort: very low. Reversibility: trivial.

### Option 5 - GitHub Actions or another hosted scheduler

Move the trigger off the laptop entirely.

Pros: not affected by sleep, lid, session state, or PowerShell wrapper
quirks. Durable logs in the hosted runner.

Cons: requires moving Gmail SMTP credentials, Gemini API key, and the
SQLite DB off the laptop, or refactoring the pipeline to write to a
remote DB / push/pull SQLite. That is a real architectural change. It
also moves the credential trust surface. It would change product scope.

Effort: high. Reversibility: medium. Out of scope unless local
reliability proves unrecoverable.

### Option 6 - APScheduler running as a persistent local process

Same family as Option 2 but lighter weight: a Python script started on
login that owns the schedule. Pros and cons mostly match Option 2.

### Option 7 - Manual-but-assisted dashboard or reminder

A small "did today's run happen?" status surface (a verifier widget, a
Cowork artifact, or a desktop shortcut) that Greg checks each morning,
with one click to run if missing.

Pros: matches the "do not over-engineer" constraint. Honest about
laptop reality.

Cons: depends on Greg's attention. Only valid as a safety net layer.

### Option 8 - Claude/Codex/Cowork Routine as executor

Restore the previously-working Claude/Codex routine to executor instead
of verifier.

Pros: it actually worked on 2026-05-26 around 08:07. Same machine, same
user, but a different host process than Task Scheduler.

Cons: depends on the Cowork/Claude routine surface running at the right
time. We already removed it from executor duty specifically because
dual-execution caused redundant runs. Re-promoting it to executor means
either accepting redundant runs or coordinating two executors, which is
worse than picking one.

## Recommended Executor/Verifier Split

```text
Primary executor:    Windows Scheduled Task "Plainville Transparency Daily" at 08:00
Catch-up executor:   User-login "due-run" check (Option 3) that runs the pipeline
                     only if today has no successful application evidence yet
Verifier:            scripts\verify_scheduled_run.ps1 (unchanged) plus the
                     Claude/Codex/Cowork routine at ~08:15 as a verification
                     surface only
Trust signal:        Application evidence (Signal B) is the canonical pass/fail.
                     Wrapper exit (Signal A) is logged but not gating.
```

Why this split:

- Windows Task Scheduler stays the optimistic morning trigger. When it works
  cleanly, nothing else fires.
- The login-due-run catches missed runs (sleep, lid closed, weekend off)
  without requiring a new always-on service or remote infrastructure.
- The two triggers cannot double-execute because both consult application
  evidence (`source_check_runs` for today) before running.
- Verification continues to use the existing read-only verifier, so we keep
  the explicit `-ExpectedDate` workflow.
- The trust signal change is the most important part. It stops gating product
  work on wrapper instrumentation that is increasingly cosmetic.

## Recommendation

**Keep Windows Task Scheduler as primary, add a login-due-run catch-up, and
move the trust gate to application evidence.**

Concretely:

1. Do not run a temporary trial of GitHub Actions, APScheduler, or any
   always-on service yet. The pipeline already works; the trigger layer
   does not need to be replaced wholesale.
2. Keep the hardened external runner. Its wrapper failures are real but
   recoverable, and the 2026-05-31 application success confirms the pipeline
   completes even when the wrapper does not.
3. Treat application-level evidence (Signal B) as the authoritative
   "daily automation is trustworthy" signal going forward.
4. Add Option 3 (user-login due-run check) as a small additional surface
   later, in its own approved implementation slice.

This is the smallest viable architecture that meets the success condition
on a Windows laptop with sleep behavior.

## Risks And Tradeoffs

- Wrapper exit codes will keep being noisy on session-state transitions.
  We accept this and rely on application evidence instead.
- Application evidence as the trust signal means we depend on the pipeline
  correctly writing `source_check_runs` rows. That is already enforced by
  the 2026-05-24 scheduler exit-non-zero-on-missing-evidence change inside
  Python. If that invariant breaks, the trust signal would silently weaken
  unless we keep verifying explicitly.
- The login-due-run check adds a second possible trigger time. The Sunday
  digest assumption ("digest at 8 AM") becomes "digest after first
  successful run of the day." That is acceptable for a private-first
  digest aimed at one reader.
- Not moving to hosted scheduling means we keep accepting laptop sleep as
  a class of risk. The login-due-run mitigates but does not eliminate it.

## Verification Standard For "Daily Automation Is Trustworthy"

Restated as a clean checklist:

```text
For a given date D:

[ ] source_check_runs contains at least one run_id starting D (YYYYMMDD)
[ ] All four priority bodies (KP School Committee, Plainville School
    Committee, Select Board, Planning Board) have status "success" for
    that run
[ ] pipeline.status --json returns ok=true
[ ] scripts\verify_scheduled_run.ps1 -ExpectedDate D returns Signal B
    pass, regardless of Signal A
```

Signal A (wrapper) is still recorded:

```text
- logs\scheduled-run-D-*.log exists
- LastTaskResult value is logged in the verification artifact
- Final Python / Runner exit markers are logged when present
```

But Signal A is no longer a gate on Civic Radar Phase 2 or any other
downstream work.

## Migration Plan (Small Reversible Steps)

Each step is an independent slice with its own approval gate.

```text
Step 1  Adopt the new trust standard in docs.
        - Update AI-CONTEXT.md and VAULT-INDEX.md to say application
          evidence is the trust signal.
        - No code change.
        - Reversible: revert the doc change.

Step 2  Update scripts\verify_scheduled_run.ps1 (separate approved slice)
        so it reports Signal A and Signal B independently and exits zero
        if Signal B passes even when Signal A fails. Today it conflates
        them.
        - Reversible: revert script.

Step 3  Write a small login-due-run script and register it as a Task
        Scheduler "At log on" trigger (separately approved). It must:
        - call pipeline.status to check today's evidence,
        - exit zero with "already covered" if today has success rows,
        - otherwise run pipeline.scheduler --run-now through the same
          hardened external runner,
        - log to logs\login-due-run-YYYYMMDD-HHMMSS.log.
        - Reversible: unregister the login trigger.

Step 4  Observe two weeks of mixed behavior. Track:
        - which trigger covered each day,
        - whether Signal A ever flipped clean naturally,
        - any double-execution attempts (should be zero by design).

Step 5  Decide whether Windows Task Scheduler 08:00 trigger is still
        worth keeping or whether the login-due-run alone is enough.
        Do not preempt this decision now.
```

## What Not To Do Yet

```text
- Do not change Task Scheduler configuration.
- Do not replace Windows Task Scheduler with APScheduler / a Windows
  Service / NSSM in this slice.
- Do not move credentials, the SQLite DB, or scheduling to GitHub Actions
  or any hosted runner.
- Do not re-promote the Claude/Codex/Cowork Routine to executor.
- Do not change scraper, digest, alert, summarization, Wrentham, Civic
  Radar Phase 1/2, or public-site behavior.
- Do not commit to Git or push.
- Do not send an email or call Gemini manually.
- Do not start a live scheduler run for any verification purpose.
```

## What Should Happen To The Existing Windows Task And Verification-Only Routine

```text
Windows Scheduled Task "Plainville Transparency Daily":
  - Keep as primary 08:00 trigger.
  - Keep the hardened external runner and the 2026-05-30 reliability
    policy.
  - Accept that LastTaskResult will sometimes be non-zero on a sleeping
    laptop. Stop treating that alone as failure.

Claude/Codex/Cowork verification-only routine:
  - Keep verification-only. Do not re-promote to executor.
  - Continue to run scripts\verify_scheduled_run.ps1 around 08:15.
  - Update its instructions only after Step 2 above changes the script's
    pass/fail semantics, so the routine reports the new signal split.
```

## Civic Radar Phase 2 Gating Decision

Recommendation: **unblock Civic Radar Phase 2 under the new trust standard.**

The 2026-05-31 application evidence already satisfies Signal B. The Phase 2
spec is ready. Continuing to block Phase 2 on Signal A is now disproportionate
to the actual risk, and continues to drift the project from outcomes to
process.

Caveat: this unblock is conditional on Step 1 (adopt the new trust standard
in docs) being approved first. If Greg prefers to wait until Step 3 (login
catch-up) is also implemented before unblocking Phase 2, that is a
defensible but more conservative position. Pick one.

## Open Decision For Greg

```text
Approval needed before any implementation step:

1. Adopt application-level evidence as the trust standard for "daily
   automation is trustworthy." (Step 1)
2. Authorize a separate slice for verifier script changes. (Step 2)
3. Authorize a separate slice for a login-due-run catch-up script. (Step 3)
4. Decide whether to unblock Civic Radar Phase 2 now (under the new trust
   standard, given 2026-05-31 application evidence), or wait until Step 3
   has run for a week.

No other changes are proposed in this design note.
```
