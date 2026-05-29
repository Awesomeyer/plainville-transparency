# plainville-transparency-v3

Civic transparency tool for Plainville, MA. Scrapes meeting documents from town and school
governing bodies, generates plain-English AI summaries via Gemini, and delivers them as a
weekly email digest. Alerts immediately when the KP Policy Subcommittee posts a new agenda.

Replaces [plainville-transparency-v2](https://github.com/Awesomeyer/plainville-transparency-v2),
which grew an admin pipeline and staging queue that wasn't serving the core need.

---

## What this does

- **Scrapes** agendas, minutes, and packets from CivicPlus, BoardDocs, and kingphilip.org
- **Discovers** King Philip School Committee videos from Wrentham Cable 8/Dacast
- **Summarizes** each document with Gemini 2.5 Flash (free tier)
- **Emails** a weekly digest of new summaries and newly discovered KP videos via Gmail SMTP
- **Alerts** immediately when a new KP Policy Subcommittee meeting is posted (2-day notice window)
- **Hosts** a minimal read-only website for browsing and searching summaries

---

## Architecture

```
pipeline/
  civicplus_scraper.py    ~20 Plainville municipal bodies (CivicPlus AgendaCenter)
  boarddocs_scraper.py    Plainville School Committee (BoardDocs API)
  kingphilip_scraper.py   King Philip Regional School Committee (WordPress)
  kp_videos.py            King Philip meeting video discovery (Wrentham Cable 8/Dacast)
  summarize.py            Gemini summarization; summaries auto-approved
  digest.py               Weekly digest email + KP Policy Subcommittee alert

api/
  main.py                 FastAPI app (read-only public routes only)
  routes/public.py        /, /bodies/{slug}, /meetings/{id}, /search

Scheduler (APScheduler):
  Daily   → kingphilip_scraper → alert if new Policy Subcommittee meeting
  Weekly  → all scrapers → summarize → digest email
```

---

## What was learned from v2

- **The staging/promotion pipeline wasn't needed.** Summaries auto-approve and Gemini output
  has been reliable enough not to need a manual gate.
- **King Philip packets should be sent as raw PDF.** Mixed encoding in combined packets
  confuses pypdf; Gemini reads the visual layout directly.
- **BoardDocs minutes appear on the next meeting's agenda**, not as top-level entries.
  `_parse_minutes_date()` handles four filename date patterns.
- **KP Policy Subcommittee posts with only 2-day notice** — a weekly scrape will miss meetings.
  It needs a daily scrape and an immediate alert.
- **Pydantic Settings needs `extra = "ignore"`** to avoid errors when .env has undeclared keys.
- **Clear `__pycache__` before starting the dev server** to avoid stale .pyc blocking hot reload.

---

## Setup

*(to be documented once scaffold is implemented)*

---

## Verification-first commands

The v3.5 verification-first pass is governed by:

- [ADR 001: v3.5 hybrid architecture](docs/adr-001-v3-5-architecture.md)
- [Architecture rethink](docs/architecture-rethink.md)
- [Prototype architecture inventory](docs/prototype-architecture-inventory.md)
- [Run/source-check evidence design](docs/run-source-check-evidence-design.md)
- [Verification design](docs/v3-5-verification-design.md)
- [Verification plan](docs/v3-5-verification-plan.md)

The accepted next path is a hybrid: keep v3's digest/alert/scheduler product loop,
recover v1/v2 source intelligence and parser tests, and add lightweight run/source-check
evidence so source health is proven rather than inferred.

Start v3.5 work by checking current repo and database health before changing scraper,
digest, alert, or summarization behavior:

```powershell
uv run python -m pipeline.status
```

To verify live source reachability without inserting documents, summarizing, alerting,
or sending email, run:

```powershell
uv run python -m pipeline.source_check
```

This command writes only `source_check_runs` evidence rows. Use `--body "Select Board"`
or `--body "Planning Board"` to limit scope, and `--json` for machine-readable output.

To import recent source documents without summarizing, alerting, digesting, or sending email:

```powershell
uv run python -m pipeline.source_import
```

Use `--body "King Philip School Committee"`, `--body "Plainville School Committee"`,
`--body "Select Board"`, or `--body "Planning Board"` to limit scope. CivicPlus imports
respect the resolved body name, so shared notices in the Select Board category are not
inserted unless they resolve to Select Board.

If the local `uv` environment is broken, the command can also run with any Python 3.12+
interpreter because it only uses the standard library unless `python-dotenv` is available:

```powershell
python -m pipeline.status
```

The status report is read-only. It inspects the SQLite database and reports priority body
coverage, source recency, summary counts, alert candidates, existing commands, and missing
v3.5 verification pieces.

Run the current dependency-free tests with:

```powershell
uv run python -m unittest discover -s tests
```

Preview the rendered weekly digest without Gmail config or sending:

```powershell
uv run python -m pipeline.digest --digest-only --dry-run --preview-html tmp/digest-preview.html
```

## Daily automation on Windows

For normal use, do not run the individual import/summarize/digest commands by hand.
The authoritative unattended path is the Windows Scheduled Task named
`Plainville Transparency Daily`.

On this machine, the active task intentionally points to the hardened external runner:

```text
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1
```

That external runner is the trusted scheduled boundary. It uses a trusted Python
executable outside the repo, adds the repo root and `.venv\Lib\site-packages` to
`PYTHONPATH`, runs `python -m pipeline.scheduler --run-now`, and writes durable logs to:

```text
logs\scheduled-run-YYYYMMDD-HHMMSS.log
```

Claude/Codex routines may be useful for verification reminders, but they should not be
treated as the authoritative daily pipeline if the Windows task is active. If a routine is
also running `pipeline.scheduler --run-now`, it is a redundant second pipeline surface and
should be disabled or changed to verification-only.

To install a repo-local Windows Scheduled Task on a different machine, run from the repo
root:

```powershell
.\scripts\install_windows_task.ps1
```

By default this registers `Plainville Transparency Daily` at 8:00 AM local time. The task
runs:

```powershell
.\scripts\run_pipeline.ps1
```

That wrapper uses a trusted Python executable outside the repo plus the repo root and
`.venv\Lib\site-packages` on `PYTHONPATH`; it does not call `uv run` or
`.venv\Scripts\python.exe` during unattended execution. The scheduler command is still
`python -m pipeline.scheduler --run-now`, which performs the daily priority-body scrape,
summarizes new priority-body documents, checks KP Policy Subcommittee alerts, refreshes
KP meeting video discovery, and sends the weekly digest only on the configured weekly
day. The scheduled priority bodies are King Philip School Committee, Plainville School
Committee, Select Board, and Planning Board. The first KP video discovery run records the
existing playlist as baseline; later newly discovered videos are eligible for the weekly
digest. The default weekly digest day is Sunday; override it in `.env` with
`SCHEDULER_WEEKLY_DAY=mon`, `tue`, etc.

The repo runner writes scheduled-run logs under `logs\scheduled-run-YYYYMMDD-HHMMSS.log`.
Task Scheduler may point at the external hardened runner instead of `scripts\run_pipeline.ps1`.
Check the task action before assuming which wrapper is active.

To verify a completed scheduled run without starting a live run, sending email, or calling
Gemini:

```powershell
.\scripts\verify_scheduled_run.ps1
```

For a specific scheduled-run date:

```powershell
.\scripts\verify_scheduled_run.ps1 -ExpectedDate 20260525
```

The verifier reads Task Scheduler state, inspects the matching `logs\scheduled-run-*.log`
for Python/runner exit markers, and runs the read-only `pipeline.status --json` report to
confirm whether `source_check_runs` advanced with a current-date run id.

To preview the task registration without changing Windows Task Scheduler:

```powershell
.\scripts\install_windows_task.ps1 -WhatIfRun
```

To run the same daily job immediately without installing the task:

```powershell
.\scripts\run_pipeline.ps1
```

Only use `-ForceDigest` when you intentionally want to send a digest outside the configured
weekly day.

---

## Environment variables

See `.env.example` for all required variables.

---

## Stack

| Layer | Technology |
|-------|-----------|
| Web framework | FastAPI + Uvicorn |
| Database | SQLite |
| AI summaries | Gemini 2.5 Flash via `google-genai` |
| Scraping | `requests` + `beautifulsoup4` |
| PDF extraction | `pypdf` |
| Email | Gmail SMTP (`smtplib`) |
| Scheduler | APScheduler |
| Deployment | Railway or Fly.io (free tier) |
