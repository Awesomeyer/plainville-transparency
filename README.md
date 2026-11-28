# plainville-transparency-v3

Civic transparency tool for Plainville, MA. Scrapes meeting documents from town and school
governing bodies, generates plain-English AI summaries via Gemini, and delivers new items
as a daily email digest. Alerts immediately when the KP Policy Subcommittee posts a new
agenda.

Replaces [plainville-transparency-v2](https://github.com/Awesomeyer/plainville-transparency-v2),
which grew an admin pipeline and staging queue that wasn't serving the core need.

---

## Public review/publication workflow (local rehearsal)

The [approved project specification](docs/project-spec.md) is the working baseline as of
November 25. It defines the resident experience, document and full-recording requirements,
operating policies, implementation phases, acceptance evidence, and deferred decisions.

The [Phase 1 local document runbook](docs/local-document-runbook.md) describes the manual
discovery-to-Terra-to-page command and its offline demonstration.

Current product direction: [automatic publication design](docs/automatic-publication-design.md)
(November 18). Generate summaries and publish automatically; factual verification/pass-fail
gates, claim filtering and error suppression/restoration are deferred. The existing
production human-gated implementation below is unchanged.

A separate [local prototype](docs/direct-publication-local-runbook.md) now demonstrates
the direct flow with a saved-response replay and the existing meeting-page template.
It does not enable public publication. A [repeatable Terra runner](docs/terra-runner-local-runbook.md)
now generates from a saved PDF through ChatGPT-signed-in Codex, publishes the whole response
locally, and records runtime and before/after allowance observations. Identical inputs reuse
the saved result. It is separate from the daily pipeline.

The private automatic-publication Stage 1 rehearsal has a separate
[runbook](docs/automatic-publication-stage1-runbook.md). It exercises synthetic decision
checks and writes private HTML/email artifacts only; it does not replace production human
actions or qualify real sources.

[Operator guide](docs/public-record-operator-guide.md) ·
[Accepted policy](docs/public-record-review-publication-policy.md) ·
[Implementation specification](docs/public-record-workflow-spec.md)

Draft, validated and approved candidates stay private until separate explicit publication.
Withdrawals suppress generated text on meeting pages and search. Public HTTP is query-only;
legacy AI summaries no longer render or match searches. The local CLI only accepts marked
disposable databases. To exercise all lifecycle states with simulated humans and synthetic
source rows, use a new output directory:

```powershell
.\.venv\Scripts\python.exe -B -m tests.rehearse_public_record_workflow `
  --output tmp\publication-workflow-new-rehearsal
```

No live database, external call or real approval is needed. `CORRECTIONS_EMAIL` remains
unset until Greg supplies an address. Prototype display requires both `ENVIRONMENT=local`
and `LOCAL_PUBLIC_RECORD_DEMO=true`; production schema absence is metadata-only.

## What this does

- **Scrapes** agendas, minutes, and packets from CivicPlus, BoardDocs, and kingphilip.org
- **Discovers** meeting videos from Wrentham Cable 8/Dacast/TelVue and Plainville North TV
- **Summarizes** each document with Gemini 2.5 Flash in the existing daily pipeline (the connected project is paid Tier 1); the local prototype uses Terra through Codex
- **Emails** a daily digest of unsent summaries and newly discovered KP videos via Gmail SMTP
- **Alerts** immediately when a new KP Policy Subcommittee meeting is posted (2-day notice window)
- **Hosts** a minimal read-only website for browsing and searching summaries

---

## Architecture

```
pipeline/
  civicplus_scraper.py    ~20 Plainville municipal bodies (CivicPlus AgendaCenter)
  boarddocs_scraper.py    Plainville School Committee (BoardDocs API)
  kingphilip_scraper.py   King Philip Regional School Committee (WordPress)
  kp_videos.py            King Philip meeting video discovery (Wrentham Cable 8/Dacast/TelVue)
  northtv_videos.py       Plainville Select Board, Planning Board, and School Committee videos
  recordings.py           v3.6 recording queue and manual pilot artifacts
  early_read.py           sampled automatic KP Early Read for the private digest
  summarize.py            Gemini summarization; summaries auto-approved
  digest.py               Daily once-only digest email + KP Policy Subcommittee alert

api/
  main.py                 FastAPI app (read-only public routes only)
  public_record_contract.py  versioned JSON validation and canonical fingerprints
  public_records.py       separate, prebuilt public meeting-record prototypes
  rendering.py            Markdown sanitizer and approved source-URL policy
  routes/public.py        /, /bodies/{slug}, /meetings/{id}, /search, /corrections

migrations/public/        numbered, checksummed public-record up/down migrations
public_records/           reviewed versioned public-record JSON fixtures

Scheduler (APScheduler):
  Daily   → kingphilip_scraper → alert if new Policy Subcommittee meeting
  Daily   → all scrapers → summarize → digest email if unsent items exist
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

### Public-record Phase 2 rehearsal

The public-record schema is approved only for disposable-copy rehearsal. The command refuses
the live `plainville.db`, refuses the configured API database path, and refuses any target
without the sidecar marker created by `create-copy`. The marker is bound to the created file's
filesystem identity; replacement files and databases with hard links are rejected. Public HTTP
routes do not import or call this migration module.

From the repository root, create one new disposable copy:

```powershell
uv run python -B -m pipeline.public_record_migrations create-copy `
  --source plainville.db `
  --db tmp\phase2-rehearsal.db
```

Apply and inspect the numbered migrations:

```powershell
uv run python -B -m pipeline.public_record_migrations apply --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations inspect --db tmp\phase2-rehearsal.db
```

Repeat `apply` to prove checksum-verified idempotence, then persist the reviewed meeting 177
contract into that copy and inspect it:

```powershell
uv run python -B -m pipeline.public_record_migrations apply --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations seed-meeting-177 `
  --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations inspect --db tmp\phase2-rehearsal.db
```

Roll back all public migrations and inspect the restored private-only copy:

```powershell
uv run python -B -m pipeline.public_record_migrations rollback --db tmp\phase2-rehearsal.db
uv run python -B -m pipeline.public_record_migrations inspect --db tmp\phase2-rehearsal.db
```

The inspector compares all private-table row counts and deterministic full-row fingerprints,
plus document summary/alert flags, summary/video digest flags, and recording status counts,
against the baseline captured at copy creation. The v1.0.0 JSON Schema can be printed without
opening any database:

```powershell
uv run python -B -m pipeline.public_record_migrations contract-schema
```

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

Preview the rendered digest without Gmail config or sending:

```powershell
uv run python -m pipeline.digest --digest-only --dry-run --preview-html tmp/digest-preview.html
```

To resolve a known KP PEG/TelVue video link without writing to the database:

```powershell
uv run python -m pipeline.kp_videos --add-url https://u.peg.tv/s/npubgw --dry-run
```

KP TelVue playlist discovery uses Wrentham Community Media's KP School Committee playlist:

```text
https://videoplayer.telvue.com/player/LEFTt0-lrx6nz0SEg8dynDnJ6DmlvOui/playlists/11739
```

To preview Plainville North TV video discovery without writing to the database:

```powershell
uv run python -m pipeline.northtv_videos --dry-run
```

To preview v3.6 KP recording metadata queue creation from existing video rows without
downloading media or transcribing audio:

```powershell
uv run python -m pipeline.recordings discover --dry-run
uv run python -m pipeline.recordings queue
```

To inspect caption availability for one selected queued recording without downloading
media or transcribing audio:

```powershell
uv run python -m pipeline.recordings inspect-captions --provider-id 1026491
```

To mark exactly one queued recording as selected for a future audio pilot without
downloading media or transcribing audio:

```powershell
uv run python -m pipeline.recordings select-pilot --provider-id 1026491
```

To plan the selected recording's future audio pilot without requesting media, downloading,
or transcribing:

```powershell
uv run python -m pipeline.recordings plan-audio --provider-id 1026491 --dry-run
```

To prepare local, unpublished Phase 2 pilot artifacts for the single approved KP recording
without downloading media segments, extracting audio, transcribing, summarizing, emailing,
or publishing:

```powershell
uv run python -m pipeline.recordings prepare-pilot-artifacts --provider-id 1026491
uv run python -m pipeline.recordings prepare-pilot-artifacts --provider-id 1026491 --fetch-media-manifest
```

To prove local extraction plumbing for only one short audio slice from the approved pilot
recording, without full-meeting media download, full audio extraction, transcription,
summarization, emailing, or publishing:

```powershell
uv run python -m pipeline.recordings extract-audio-slice --provider-id 1026491 --start-seconds 0 --duration-seconds 30
```

To create one local, unpublished Phase 3 Early Read packet shell for a selected KP
recording without requesting media or invoking transcription:

```powershell
uv run python -m pipeline.recordings create-early-read-packet --provider-id 1026491 --agenda-section "Budget update" --slice 0-30 --dry-run
uv run python -m pipeline.recordings create-early-read-packet --provider-id 1026491 --agenda-section "Budget update" --slice 0-30
```

The non-dry-run command writes only an ignored local `early-read-packet.md` under the
selected recording artifact directory. The shell records provenance, selected labels and
offsets, transcript/backend metadata, timestamped candidate-observation fields, confidence,
human-review status, and unresolved names/votes/action items. It does not alter the queue
row or publish the packet.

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
KP meeting video discovery, and sends a digest if unsent summaries or videos exist. KP
video discovery checks the older Wrentham/Dacast playlist, the KP-specific TelVue
playlist, and North TV archive pages for Select Board, Planning Board, and Plainville
School Committee. Known KP PEG/TelVue direct links can also be imported with
`pipeline.kp_videos --add-url`. The scheduled priority bodies are King Philip School
Committee, Plainville School Committee, Select Board, and Planning Board. The first video
discovery run for a body records the existing archive as baseline; later newly discovered
videos are eligible for the once-only daily digest. Summaries and videos are marked with
`digest_sent_at` after a real send so they are not intentionally repeated.

Meeting videos appear in the private digest as links only. The digest does not download
recording audio, transcribe videos, or generate or embed sampled Early Reads.
`pipeline.recordings` and the standalone recording tools remain available for local pilot work.

For local pilot work, the project pins `imageio-ffmpeg` and `faster-whisper`; the bundled
ffmpeg binary does not rely on a system PATH install. Full-meeting and non-KP transcription
remain manual and approval-gated; sampled KP TelVue Early Reads use the private digest path
described above.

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

`-ForceDigest` is retained for compatibility, but the scheduler now checks for unsent
digest items every daily run.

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
