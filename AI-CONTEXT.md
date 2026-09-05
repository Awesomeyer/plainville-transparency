# AI-CONTEXT: plainville-transparency-v3

Read this before editing code, running pipeline commands, or touching the database.
See README.md for full command reference and architecture details.

---

## Current phase

v3.5 verification-first. The accepted path: keep v3's digest/alert/scheduler product loop,
recover v1/v2 source intelligence, and add lightweight run/source-check evidence so source
health is proven rather than inferred.

v3.6 is governed by the 2026-09-05 amendment to
`docs/adr-002-v3-6-video-transcripts.md`. The manual packet helper remains available. For a
new, non-baseline KP TelVue video, the existing daily pipeline may also generate six local
two-minute `faster-whisper tiny.en` samples and include an explicitly unofficial Early Read
in the sole user's private digest. Generation failure must not block the ordinary video
link. Historical backfill, full-meeting transcription, non-KP processing, and public-site
publication remain outside the approved boundary.

The private digest renders only recording provenance (body, meeting date, title, source)
and a table containing timestamp, agenda label, notes, and confidence in notes.

Always run this before making changes:

```powershell
uv run python -m pipeline.status
```

---

## Database safety

`plainville.db` is the live database. There are no migrations and no recovery path if it
is destroyed.

**Back it up before any bulk operation:**

```powershell
Copy-Item plainville.db plainville.db.bak
```

After every scrape, verify attribution with:

```sql
SELECT body_slug, COUNT(*) FROM documents_pipeline GROUP BY body_slug ORDER BY body_slug;
```

If one body has a suspiciously large count, the shared-category deduplication logic is not
working. Do not proceed to summarize until counts look correct.

**Why these rules exist:** In v1, an unattended overnight task destroyed the database by
replacing it with a broken symlink. Everything had to be rebuilt from scratch.

---

## Unattended task boundary

Never create or run background tasks (CronCreate, Cowork routines, scheduled scripts) that
modify the database without an explicit backup first and user approval.

The authoritative unattended pipeline is the Windows Scheduled Task `Plainville Transparency
Daily`, which runs the external hardened runner at:

```
C:\Users\wehme\Dev\system-security-check\scripts\plainville_scheduled_runner.ps1
```

Do not create a second pipeline surface that also runs `pipeline.scheduler --run-now`.
If adding automation, verify first that the scheduled task is not already covering that work.

---

## External service boundaries

Stop and confirm before:

- Running any scraper against a live source (CivicPlus, BoardDocs, kingphilip.org, Dacast)
- Calling Gemini (costs API quota even on free tier)
- Sending email via Gmail SMTP
- Modifying the Windows Scheduled Task

Safe to run without confirmation:
- `pipeline.status` (read-only)
- `pipeline.source_check` (writes only `source_check_runs` evidence rows, no documents)
- `pipeline.digest --dry-run` (no email sent)
- Tests: `uv run python -m unittest discover -s tests`

---

## Key docs

- `docs/adr-001-v3-5-architecture.md` — accepted architecture decisions
- `docs/v3-5-verification-plan.md` — current verification plan
- `docs/v3-5-verification-design.md` — verification design
- `docs/run-source-check-evidence-design.md` — source check evidence design
