# Verification — Phase 1 Config Types — 2026-05-26

Scope: verify the Civic Radar Phase 1 behavior-neutral type/config slice
implemented as `pipeline/config.py` plus `tests/test_config.py`.

Source spec:
`C:\Users\wehme\Dev\civic-radar\Civic Radar\PHASE-1-SPEC.md`.

No scraper, summarizer, digest, alert, scheduler, deployment, or
public-site behavior was changed. No email or alert was sent. No live
Gemini command was run. No database row was modified. No Windows
Scheduled Task was touched.

## Result

Phase 1 is **landed and behavior-neutral**. The earlier Cowork
cross-environment caveat was closed from the Windows project environment
on 2026-05-26.

## Files added

```text
pipeline/config.py           (~270 lines)
tests/test_config.py         (~270 lines)
docs/verification-phase1-config-types-2026-05-26.md  (this file)
```

No other file under `pipeline/`, `api/`, `tests/`, or `scripts/` was
modified. Confirmed by `git status` before and after the slice.

## Acceptance criteria (from PHASE-1-SPEC.md §7)

| # | Criterion | Status |
|---|-----------|--------|
| 1 | `pipeline/config.py` exists, exports the four `SourceConfig` subclasses, the union, `PlatformScraper`, `PLATFORM_REGISTRY`, `register_platform`, `get_platform_scraper` | met |
| 2 | `tests/test_config.py` exists with all four logical tests; all pass | met (23 test methods, all passing — see below) |
| 3 | Existing test suite continues to pass with zero modifications | met (baseline 67, total 90, delta = +23) |
| 4 | No diff to any file under `pipeline/` other than the new `config.py`; no diff to `scheduler.py`, `digest.py`, `status.py`, `summarize.py`, `db.py`, `source_check.py`, `source_import.py`, or any scraper module | met |
| 5 | No new third-party dependencies | met (stdlib only: `dataclasses`, `typing`, `collections.abc`) |

## Test evidence

### Focused: `python -m unittest tests.test_config -v`

```text
Ran 23 tests in 0.001s

OK
```

The spec called for four logical tests; each was split into multiple
`test_*` methods for clearer per-assertion failure messages:

- `TestLosslessExpressibility` — 14 method-level assertions covering
  CivicPlus / BoardDocs / King Philip fields against live module constants
  (`civicplus_scraper.BASE_URL`, `_TITLE_BODY_PATTERNS`,
  `BODY_NAME_OVERRIDES`, `_SHARED_NOTICE_CATEGORIES`,
  `scheduler._CIVICPLUS_SCHEDULED_BODIES`, `boarddocs_scraper.COMMITTEE_ID`,
  `BODY_SLUG`, `CRAWL_DELAY`, `_HEADERS`, `kingphilip_scraper.LISTING_URL`,
  `BODY_SLUG`).
- `TestRoundTrip` — 4 methods covering `asdict` round-trip via each
  subclass's `from_dict`.
- `TestProtocolConformance` — 2 methods (positive stub passes
  `isinstance(PlatformScraper)`, missing-method stub fails it).
- `TestRegistry` — 3 methods (registry empty at import, `KeyError` when
  empty, register-then-get returns instance bound to the config).

### Full suite: `python -m unittest discover -s tests`

```text
Ran 90 tests in 1.309s

OK
```

Baseline before Phase 1 (counted by grep `^    def test_` across
`tests/*.py`): 67 tests. Total after Phase 1: 90. Delta: +23. Zero
regressions; no test was modified.

### Ruff

`ruff check pipeline/config.py tests/test_config.py` → All checks passed
(exit 0). Also `ruff check .` → All checks passed (exit 0).

One UP040 finding surfaced and was fixed during the implementation:
ruff requires PEP 695 `type X = ...` syntax (Python 3.12+) instead of
`TypeAlias`-annotated assignments. Both type aliases (`PlatformName` and
the `SourceConfig` union) now use the `type` keyword, matching the
project's `target-version = "py312"` ruff config.

### `pipeline.status --json`

Originally not run in the Cowork verification sandbox — the Linux sandbox's bundled SQLite
(3.37.2) cannot read `plainville.db` which was last written by SQLite
3.50.0004 (per `file plainville.db`). Reading raises
`sqlite3.DatabaseError: database disk image is malformed` even from a
clean read-only connection on a copy of the file. The database file
itself is structurally valid (correct SQLite magic bytes, recognized by
GNU `file`); the failure is exclusively an old-library-reading-new-file
issue inside the sandbox.

Windows re-confirmation completed from
`C:\Users\wehme\Dev\plainville-transparency-v3` on 2026-05-26 using the
project environment:

```powershell
uv run python -m unittest discover -s tests
uv run python -m pipeline.status --json
uv run ruff check .
```

Observed outcomes:

- Unit tests: 90 passed, 0 failed.
- Focused config tests: 23 passed, 0 failed.
- Ruff: all checks passed.
- Status JSON: `ok: true`; `source_check_runs` remained 76; latest
  priority source-check run id remained `20260526T082038`.

The next remaining gate is not Phase 1 config verification. It is the
ordinary Windows Scheduled Task trust gate: let the next natural 8:00 AM
run execute and verify it with `scripts\verify_scheduled_run.ps1`.

## Design notes worth preserving

### Why `kw_only=True` on the dataclasses

The spec's worked examples in §5 of PHASE-1-SPEC.md construct configs
entirely via keyword arguments. The base `SourceConfigBase` has the
non-default fields `platform` and `name` followed by the default
`enabled: bool = True`, and subclasses re-annotate `platform` with a
default literal. Without `kw_only=True`, Python's dataclass machinery
would reject the subclass with "non-default argument follows default
argument" because of the reordering. `kw_only=True` removes positional
ordering as a constraint and matches how every example call site uses
the configs. The PHASE-1-SPEC code blocks did not show `kw_only=True`
explicitly; this is a transparent compatibility addition that does not
change the spec's externally visible shape.

### Per-class `from_dict` is now part of the contract

PHASE-1-SPEC §6.2 noted `from_dict` as an optional convenience for the
round-trip test. The implementation adds it to every subclass
(`CivicPlusSourceConfig`, `BoardDocsSourceConfig`,
`CustomWebSourceConfig`, `PythonModuleSourceConfig`, and
`DocClassificationRule`). The body of each method handles the
`asdict`-to-tuple/frozenset/nested-dataclass conversions that pure
`cls(**data)` would not. Phase 6 YAML loading will reuse the same entry
points without redesign.

### `Any` import is used in the Protocol body, not exposed

`PlatformScraper.scrape` types `db: DB` and returns
`list[SourceCheckResult]`. The `Any` import in `pipeline/config.py` is
retained for the `PythonModuleSourceConfig.extra` field, where the
escape hatch values are deliberately untyped to the framework.

### Side-effect-free import

`PLATFORM_REGISTRY` is module-level empty `dict`. `register_platform`
mutates it but is never called by `pipeline.config` itself. The test
`TestRegistry.test_registry_starts_empty_at_import` captures the
registry state at the top of the test module — before any other test
class runs — and asserts it equals `{}`. This guards against scope
creep: if a future change accidentally has a scraper module register
itself at import time, the assertion fails.

## Hold list still in force

Per the design boundary established 2026-05-26 (see VAULT-INDEX.md
entry) the following remain on hold and were not touched by this slice:

- Wrentham scraping or YAML loading
- Body-slug namespacing / backfill (Phase 7 of the migration sequence)
- Repo rename to `civic-radar`
- Scheduler behavior changes (Phase 2+ invocation refactor)
- Phase 2 scraper invocation refactor (registering concrete classes in
  `PLATFORM_REGISTRY`) — gated on one clean ordinary 8:00 AM scheduled
  run

## Next implementation boundary

Phase 2: refactor `pipeline/boarddocs_scraper.py` to consume a
`BoardDocsSourceConfig` and register the class in `PLATFORM_REGISTRY`.
Smallest scraper, fewest constants, single body. Verification: dry-run
behavior must match the pre-Phase-2 baseline byte-for-byte on the same
input.

Phase 2 should not begin until the next ordinary 8:00 AM scheduled run
produces fresh source-check evidence via
`scripts\verify_scheduled_run.ps1`.
