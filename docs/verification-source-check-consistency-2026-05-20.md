# Source-Check Consistency Verification - 2026-05-20

## Scope

Continue the v3.5 verification-first pass by inspecting the existing
`SourceCheckResult` / `source_check_runs` implementation and closing only the remaining
consistency gap.

Out of scope for this pass:

- digest behavior
- alert behavior
- summarization behavior
- deployment behavior
- public-site behavior

## Existing Implementation Found

The repo already had:

- `pipeline/source_checks.py` with `SourceCheckResult`, `source_key`,
  `check_mode`, and `record_source_check_result`.
- `source_check_runs` schema and DB helpers in `pipeline/db.py`.
- `pipeline/source_check.py` evidence-only source checks.
- `pipeline/source_import.py` controlled recent document import.
- Scraper-level evidence in BoardDocs, King Philip, and CivicPlus code.

## Change Made

The remaining gap was not missing source-check infrastructure. It was inconsistent
result-object flow:

- `CivicPlusScraper.record_source_checks()` recorded rows but returned row ids.
- `source_import` recorded CivicPlus results, then recomputed separate result objects.
- `scheduler._phase_scrape()` recorded source-check rows but discarded the result objects.

This pass made those paths return the same `SourceCheckResult` objects they record:

- `CivicPlusScraper.record_source_checks()` now returns recorded `SourceCheckResult`
  objects.
- `source_import` now returns the recorded CivicPlus result objects directly.
- `scheduler._phase_scrape()` now returns a combined list of BoardDocs, CivicPlus, and
  King Philip source-check results for the shared scrape run.

No scrape selection, insert, digest, alert, summarization, deployment, or public-site
behavior was intentionally changed.

## Focused Tests Added

Added tests covering:

- CivicPlus recording returns the same source-check result objects it records.
- `source_import.run_source_import()` returns recorded CivicPlus result objects.
- `scheduler._phase_scrape()` returns the full shared-run source-check result list.

## Verification Commands

```powershell
uv run python -m unittest tests.test_source_checks
uv run python -m unittest discover -s tests
uv run ruff check .
uv run python -m pipeline.status --json
```

Results:

- `tests.test_source_checks`: 12 tests passed.
- Full test suite: 54 tests passed.
- Ruff: all checks passed.
- Status JSON: `ok=true`, `source_check_runs=48`, no active `missing_or_unclear` items.

Current status also shows `unsummarized_documents=10`; this was not changed in this pass
because summarization behavior was explicitly out of scope.

## Follow-up: Priority-Only Scheduler Trial

After review, the daily automation was narrowed to the v3.5 priority bodies:

- King Philip School Committee
- Plainville School Committee
- Select Board
- Planning Board

The standalone CivicPlus scraper can still collect broadly when deliberately run. The daily
scheduler now runs CivicPlus with explicit `body_filter` values for Select Board and
Planning Board, and the scheduler summarization phase only calls the summarizer for the
four priority bodies.
