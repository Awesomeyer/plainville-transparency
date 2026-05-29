# v3.5 Verification Design

## Purpose

Plainville Transparency v3.5 was initially framed as a verification-first pass over the
existing v3 system. That framing is now paused until the architecture review in
`docs/architecture-rethink.md` decides whether v3 is the right base.

If v3 remains the base, the immediate goal is to make the current pipeline inspectable:

```text
scrape -> summarize -> alert/digest -> inspect evidence -> adjust
```

The first useful version should answer basic operational questions without sending email,
calling Gemini, or changing source behavior:

- Does the database contain the expected tables and records?
- Which priority bodies have current source data?
- Which priority bodies are missing or stale?
- How many documents are unsummarized?
- Are there obvious alert candidates?
- What command should be run next?
- Can the DB insert/query layer be tested without network access?

## Product Boundary

v3.5 is private-first civic monitoring.

Priority bodies:

- King Philip School Committee
- Plainville School Committee
- Select Board
- Planning Board

Failure-alert priority bodies:

- King Philip School Committee
- Plainville School Committee
- Select Board

Planning Board matters for the digest and status report, but Planning Board source failure
should not produce immediate failure email in the first useful version.

## Verification Boundary

If the architecture review chooses to continue from v3, this pass may add:

- Read-only status and health reporting.
- Tests for pure database behavior.
- Tests for read-only reporting behavior.
- Documentation for reliable commands.
- Dry-run/demo artifacts.
- Small command-surface improvements when needed for verification.

Before an architecture decision, this pass should not change:

- Scraper source selection or parsing behavior.
- Summarizer prompts, model calls, or document selection.
- Digest content rules.
- Email alert behavior.
- Scheduler behavior.
- Public website behavior.

Any change to those runtime behaviors should wait until the current behavior is covered by
at least one command, one test or dry-run, and one human-readable status artifact.

## Test Strategy

Use dependency-free `unittest` tests first because the local `uv` environment is currently
unreliable and `pytest` is not declared in project dependencies.

Initial test scope:

- `pipeline.db`
  - Schema is created on connect.
  - `fetchone` and `fetchall` return dictionaries.
  - `ensure_body` creates body rows idempotently.
  - `insert_document` creates a meeting and document together.
  - Multiple documents for the same body/date reuse the same meeting.
  - `url_already_fetched` reflects source URL presence.
  - Duplicate source URLs fail clearly through SQLite uniqueness.

- `pipeline.status`
  - Missing database returns a structured error report.
  - Existing database returns counts for bodies, meetings, documents, summaries, and
    unsummarized documents.
  - Priority bodies report recent, stale, or missing status.
  - KP Policy and DEI/CRT alert candidate counts are visible.
  - Text output includes the sections a human needs for review.
  - JSON output is valid for future automation or archived demo artifacts.

## Trust Model

The status command is deliberately read-only. It should open SQLite with `mode=ro` and
should not mutate the database while reporting.

The DB tests may use temporary SQLite databases. They should not touch `plainville.db`.

The first test suite should run with:

```powershell
uv run python -m unittest discover -s tests
```

`ruff` may validate syntax and style, but it is not a substitute for running the tests.

## Known Environment Risk

The copied `.venv` initially pointed at a missing uv-managed Python path. On 2026-05-16,
`uv run python -m unittest discover -s tests` was allowed to access uv's cache, downloaded
Python 3.12.13, recreated `.venv`, and passed the tests.

Future Codex sandbox runs may still need approval when `uv` accesses cache or Python
installations outside the workspace.
