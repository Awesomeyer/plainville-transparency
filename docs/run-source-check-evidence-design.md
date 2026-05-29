# Run And Source-Check Evidence Design

## Purpose

The current status report infers source health from document recency. That is useful, but
it cannot answer the v3.5 trust question:

```text
Were the priority sources actually checked, and what happened when they were checked?
```

This design adds the smallest useful evidence layer before changing scraper, summarizer,
digest, or alert behavior.

## Decision

Add one lightweight SQLite table for source-check evidence:

```text
source_check_runs
```

Use a shared `run_id` string to group rows from the same scheduler/manual run. Do not add a
full pipeline-run table yet. Do not restore v2 staging or admin queues.

Each priority source check should produce one row.

Priority source rows:

- King Philip School Committee
- Plainville School Committee
- Select Board
- Planning Board

Other bodies may also produce rows later, but v3.5 should start with priority sources.

## Proposed Schema

```sql
CREATE TABLE IF NOT EXISTS source_check_runs (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id                 TEXT NOT NULL,
    source_key             TEXT NOT NULL,
    scraper_name           TEXT NOT NULL,
    body_slug              TEXT NOT NULL,
    check_mode             TEXT NOT NULL DEFAULT 'recent'
                               CHECK (check_mode IN ('recent', 'full', 'dry_run')),
    status                 TEXT NOT NULL
                               CHECK (status IN ('success', 'partial', 'failed', 'skipped')),
    started_at             TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at            TEXT,

    meetings_found          INTEGER NOT NULL DEFAULT 0,
    documents_found         INTEGER NOT NULL DEFAULT 0,
    documents_inserted      INTEGER NOT NULL DEFAULT 0,
    documents_skipped       INTEGER NOT NULL DEFAULT 0,
    errors_count            INTEGER NOT NULL DEFAULT 0,
    error_summary           TEXT,

    latest_document_date    TEXT,
    latest_source_url       TEXT,
    artifact_path           TEXT,

    created_at              TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_source_check_runs_body_time
ON source_check_runs (body_slug, started_at);

CREATE INDEX IF NOT EXISTS idx_source_check_runs_run
ON source_check_runs (run_id);
```

## Field Notes

- `run_id`: groups checks from one manual or scheduled run. Use a timestamp-like ID first;
  no need for a separate parent table yet.
- `source_key`: stable source identifier such as `kingphilip_school_committee`,
  `plainville_school_committee_boarddocs`, `select_board_civicplus`.
- `scraper_name`: current module/source family, such as `kingphilip_scraper`,
  `boarddocs_plainville`, `civicplus_plainville`.
- `body_slug`: human-facing body key already used by v3.
- `check_mode`: distinguishes daily recent checks from full/backfill/dry-run checks.
- `status`: `success` means the source was checked and parsed; `partial` means some records
  were found but errors occurred; `failed` means the source could not be checked; `skipped`
  means intentionally not checked.
- `documents_found`: number of source documents discovered before dedup.
- `documents_inserted`: number inserted into `documents`.
- `documents_skipped`: dedup/skipped count.
- `latest_document_date`: newest meeting/document date seen during that check.
- `artifact_path`: optional path to a text/JSON report when a run produces a reviewable
  artifact.

## Why One Table

A two-table design (`pipeline_runs` plus `source_check_runs`) is cleaner long-term, but not
needed yet. The v3.5 trust gap is source-specific:

- Did KP get checked?
- Did Plainville School Committee get checked?
- Did Select Board get checked?
- Did Planning Board get checked?

One table answers those questions while staying smaller than v2 staging/admin.

Add a parent `pipeline_runs` table only if later artifacts need it.

## Scraper Result Shape

Eventually each scraper should expose a small result object that can be translated into a
`source_check_runs` row.

Common shape:

```python
@dataclass
class SourceCheckResult:
    source_key: str
    scraper_name: str
    body_slug: str
    check_mode: str
    status: str
    started_at: str
    finished_at: str | None
    meetings_found: int = 0
    documents_found: int = 0
    documents_inserted: int = 0
    documents_skipped: int = 0
    errors: list[str] = field(default_factory=list)
    latest_document_date: str | None = None
    latest_source_url: str | None = None
```

Current fit:

- CivicPlus already has `ScraperStats` with categories, meetings, inserted, skipped, and
  errors. It needs per-body priority source rows, especially for Select Board and Planning
  Board.
- BoardDocs currently tracks `new_docs`, `skipped`, and `errors` internally but returns
  `None`. It should return a result for Plainville School Committee.
- King Philip currently tracks `new_docs`, `skipped`, and `errors` internally but returns
  `None`. It should return a result for King Philip School Committee.

## Status Report Behavior

After this layer exists, `pipeline.status` should show two separate concepts:

1. **Source check health**
   - latest check time,
   - check status,
   - errors,
   - inserted/skipped counts.

2. **Document freshness**
   - latest fetch,
   - latest meeting,
   - summary counts.

This matters because a source can be healthy and unchanged, or unhealthy and stale. The
current report cannot distinguish those states.

Example:

```text
Select Board
  source check: failed 2026-05-17 08:00, CivicPlus category not found
  document data: missing

Planning Board
  source check: success 2026-05-17 08:00, 0 new, 12 skipped
  document data: latest meeting 2026-05-20
```

## Failure Alert Behavior

This table should eventually drive selective failure alerts:

- Email on failed/stale source checks for:
  - King Philip School Committee
  - Plainville School Committee
  - Select Board
- Show Planning Board failures in status/digest review, but do not email immediately.

Do not implement failure emails until status can report source-check evidence clearly.

## Implementation Sequence

1. Add the table and DB helper functions. Done 2026-05-17.
2. Add tests for inserting/querying source-check rows. Done 2026-05-17.
3. Make each scraper return a result object without changing scrape behavior.
4. Record source-check rows around scraper runs.
5. Update `pipeline.status` to report source-check health separately from document
   freshness. Initial support done 2026-05-17.
6. Generate a small run artifact after a manual verification run.
7. Only then revisit digest dry-run, KP alert dry-run, and source failure alerts.

## Tests To Add First

- `insert_source_check_run` stores success, partial, failed, and skipped rows. Started.
- latest source check by body returns the newest row. Done.
- status report shows source-check health when rows exist. Done.
- status report still works when no `source_check_runs` table exists or it is empty. Done.
- failed KP/Plainville/Select Board checks are marked failure-alert priority.
- failed Planning Board checks are shown as digest-priority only.

## Non-Goals

- No admin UI.
- No manual promotion workflow.
- No scraper staging restoration.
- No new database backend.
- No automatic failure emails in the first implementation slice.
- No transcript/recording support.

## Open Questions

1. Should CivicPlus full runs create rows only for priority bodies, or for every body found?
2. Should dry-runs write evidence rows? Initial recommendation: no, unless the command is
   explicitly a verification demo.
3. Should source-check artifacts be JSON files under `artifacts/`? Initial recommendation:
   yes for demo runs, later.
4. Should `source_key` values be hardcoded constants first or stored in a source config
   table? Initial recommendation: hardcoded constants first.
