# AI-CONTEXT: plainville-transparency-v3

Read this before editing code, running pipeline commands, or touching the database.
See README.md for full command reference and architecture details.

---

## Current phase

v3.5 verification-first. The accepted path: keep v3's digest/alert/scheduler product loop,
recover v1/v2 source intelligence, and add lightweight run/source-check evidence so source
health is proven rather than inferred.

v3.6 recording/transcription has begun with Phase 1 metadata/queue only. The repo now has
`pipeline.recordings`, a `meeting_recordings` metadata table, and a manual KP queue derived
from non-baseline `meeting_videos` rows. This phase does not download media, transcribe
audio, call transcription APIs, call Gemini, send email, publish transcript content, or
change scheduler behavior. Verification artifact:
`docs/verification-v3-6-recording-metadata-queue-2026-07-01.md`.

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
