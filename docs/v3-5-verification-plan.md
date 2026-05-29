# v3.5 Verification Plan

## Current State

- Active repo: `C:\Users\wehme\Dev\plainville-transparency-v3`
- Architecture decision: `docs/adr-001-v3-5-architecture.md`
- Read-only status command exists: `python -m pipeline.status`
- README documents the status command.
- First report found stale KP and Plainville School Committee data, missing Select Board
  and Planning Board data, no recent summaries, and no real tests.
- `uv run` initially failed in the sandbox because it needed cache access outside the
  workspace, but an approved `uv run python -m unittest discover -s tests` repaired the
  copied `.venv` and passed on Python 3.12.13.
- Scraper, summarizer, digest, alert, scheduler, and public-site behavior should remain
  unchanged until the verification layer is in place.
- The project has an unresolved architecture question: v3 may be the right base, but that
  should be decided explicitly rather than assumed.

## Phase 1: Architecture Review

- Read `docs/architecture-rethink.md`.
- Read `docs/prototype-architecture-inventory.md`.
- Read `docs/adr-001-v3-5-architecture.md`.

Exit criteria:

- The repo contains an explicit architecture decision. Done:
  `docs/adr-001-v3-5-architecture.md`.
- v3.5 is confirmed as a hybrid path: v3 product loop, v1/v2 source intelligence, and
  lightweight run/source-check evidence.

## Phase 2: Control Documents

- Update this verification plan after the architecture decision.
- Update the companion verification design after the architecture decision.
- Use these docs as the project boundary before adding more behavior.

Exit criteria:

- A future session can tell what the chosen architecture is, what is out of scope, and what
  order to work in.

## Phase 3: Tests For Existing Read-Only And DB Behavior

- Review the current draft tests against the ADR.
- Port high-value v1/v2 parser and DB tests selectively.
- Add dependency-free `unittest` coverage for `pipeline.db`.
- Add dependency-free `unittest` coverage for `pipeline.status`.
- Add dependency-free `unittest` coverage for source-specific parser utilities.
- Add dependency-free `unittest` coverage for summarizer content extraction and summary
  insertion without calling Gemini.
- Keep tests on temporary SQLite databases only.
- Do not hit the network.
- Do not touch `plainville.db`.
- Update status/README command text if the test command changes.

Exit criteria:

- `uv run python -m unittest discover -s tests` passes.
- `ruff check .` passes.
- If tests cannot run locally, the blocker is documented with the exact failing command.

Status on 2026-05-17:

- Done. The suite has 30 tests covering DB insert/query behavior, status reporting,
  CivicPlus parser helpers, BoardDocs parser helpers, King Philip link parsing,
  summarizer content extraction, and summary insertion.

## Phase 4: Python Environment Repair

- Decide whether to recreate `.venv`, install a normal Python launcher, or configure `uv`
  cache access.
- Confirm the following commands work from repo root:

```powershell
python -m pipeline.status
python -m unittest discover -s tests
uv run python -m pipeline.status
uv run python -m unittest discover -s tests
```

Exit criteria:

- There is one reliable no-surprises command path for tests and status.
- README reflects that command path.

## Phase 5: Non-Destructive Pipeline Command Surface

Document or add one obvious command for each action:

- setup
- status/health
- tests
- CivicPlus scrape dry-run
- BoardDocs scrape dry-run
- King Philip scrape dry-run
- summarize dry-run
- digest dry-run
- KP alert dry-run
- local site

Exit criteria:

- A new agent or future user can run the verification loop without reading source files.
- Dry-run commands are clearly labeled if they still require secrets or may write.

## Phase 6: Minimal Run/Source-Check Evidence Design

- Decide whether source-check evidence is stored as a DB table, generated run artifact, or
  both.
- Define the fields needed to answer:
  - which source was checked,
  - when it was checked,
  - whether it succeeded,
  - what it discovered,
  - what it inserted or skipped,
  - what failed.
- Keep this smaller than v2 staging/admin unless evidence demands otherwise.

Exit criteria:

- A short design exists for the run/source-check evidence layer.
- The status command has a clear future source of truth beyond document recency.

Status on 2026-05-17:

- Design added in `docs/run-source-check-evidence-design.md`.
- Chosen first slice: one SQLite `source_check_runs` table grouped by `run_id`, plus
  scraper result objects. Generated artifacts can come later for demo/review runs.
- First implementation slice added: `source_check_runs` schema, DB helper tests, and
  status reporting that shows source-check health when evidence exists while preserving
  read-only compatibility with older DBs that do not have the table yet.

## Phase 7: Current Data Verification

Run the read-only status report against `plainville.db` and archive the useful facts:

- Table counts.
- Priority body status.
- Latest fetch by priority body.
- Latest meeting by priority body.
- Unsummarized counts.
- Recent summary counts.
- Alert candidate counts.
- Missing or unclear command behavior.

Exit criteria:

- There is a short human-readable artifact showing what the current database proves and
  does not prove.

## Phase 8: Dry-Run Email And Alert Verification

Only after the tests and command surface exist:

- Verify weekly digest dry-run behavior without sending email.
- Verify KP alert dry-run behavior without sending email.
- Record whether dry-run paths still require Gmail env variables.
- Record whether dry-run output is useful enough to review.

Exit criteria:

- Digest and alert behavior can be inspected before real mail is sent.
- Any needed behavior changes are listed separately before implementation.

## Phase 9: Scrape And Summary Verification

Only after dry-run safety is clear:

- Verify priority-source scraper commands one at a time.
- Confirm whether Select Board and Planning Board are absent because scraping failed,
  source naming changed, or commands have not been run.
- Verify summarization separately from scraping.

Exit criteria:

- Priority source freshness is explained.
- The next behavior change, if any, is based on observed evidence rather than guesswork.

## Phase 10: First Useful Demo Artifact

Create a short demo artifact after the first non-destructive verification run:

- Priority source status.
- Upcoming-week items.
- Past-week items.
- Immediate-alert candidates.
- Digest preview status.
- Failure or health notes.
- Open questions for weekly feedback.

Exit criteria:

- The project has one reviewable proof point for the v3.5 operating loop.
