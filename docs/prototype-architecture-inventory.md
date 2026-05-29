# Prototype Architecture Inventory

## Purpose

This inventory answers a question that should have been asked before building further on
v3:

```text
Did v1 or v2 get further in ways that should change the architecture decision?
```

Short answer: yes, in some dimensions. v3 is leaner and closer to the private digest
product, but v1/v2 carried source intelligence, staging/promote semantics, tests, logs,
and operational surfaces that v3 removed.

## Inspected Sources

- `C:\Users\wehme\Dev\archive\Plainville Transparency Project`
- `C:\Users\wehme\Dev\archive\plainville-transparency-v2`
- `C:\Users\wehme\Dev\archive\plainville-transparency-v3`
- Active working copy: `C:\Users\wehme\Dev\plainville-transparency-v3`

Inspected high-signal files:

- v1/v2 README and project instructions.
- v1/v2 `pipeline/db.py`.
- v1/v2 `init_db.py`.
- v1 SQL schema artifact: `plainville_schema_v3.sql`.
- v1/v2 tests.
- v1/v2 scraper function inventory.
- v3 pipeline/status/db/digest/scheduler shape.

Not yet inspected deeply:

- Actual contents of old SQLite databases.
- Detailed scraper logs.
- Source audit spreadsheet contents.
- Whether v1/v2 tests still pass.
- Whether v1/v2 site rendered better live views.

## Prototype Comparison

| Dimension | v1 Original Prototype | v2 | v3 |
|---|---|---|---|
| Product posture | Public transparency portal plus source audit | Public/admin pipeline with local/public site | Private digest/alert plus lean local site |
| DB posture | Rich civic/source schema ideas plus SQLite runtime | SQLite-only pipeline tables, staging, documents, summaries | Very lean SQLite direct insert tables |
| Ingestion model | Scrape to staging, promote to documents | Scrape to staging, promote to documents | Scrape directly to documents |
| Source intelligence | Strongest: audit spreadsheets, source schema, source policy ideas | Carries much of v1 source behavior | Simplified source handling |
| Tests | Present: DB, scraper utils, summarizer, API | Present: DB, scraper utils, API | None until current draft tests |
| Admin/review surface | Present | Present | Removed |
| Digest/alert | Not main focus | Not main focus | Main differentiator |
| Scheduler | Not main focus | Not main focus | Present |
| Local document storage | Present in CivicPlus path | Present in CivicPlus path | Removed |
| FERPA/review handling | Present, more cautious | Present, more cautious | Removed in lean product |
| Run/source health evidence | Partial through staging/logs/stats, not a clean run model | Partial through staging/logs/stats | Inferred from document recency only |

## What v1/v2 Got Further On

### 1. Source Audit And Civic Domain Model

v1 had two source audit spreadsheets and a rich schema artifact. That schema included:

- body/source metadata,
- consistency and archive-depth ideas,
- source platforms,
- scraper policies,
- video sources,
- public records request posture,
- OML compliance fields,
- review-gate concepts,
- staging and promotion.

This is too much for the first useful private digest, but it reflects real civic-domain
thinking that v3 flattened away.

Recovery value:

- Keep source inventory concepts.
- Keep per-source policy/rate-limit/user-agent posture.
- Keep the idea that "source health" is separate from "document exists."
- Do not port the whole schema wholesale.

### 2. Staging And Promotion

v1/v2 used:

```text
scraper_staging -> promote_document -> documents_pipeline -> summaries_pipeline
```

The tests covered staged insertion, deduplication, promotion, promotion state, and
promotion failure behavior.

This is heavier than v3 direct insert, but it solved one thing v3 currently lacks:
separating "the scraper saw something" from "the app accepted it as a document."

Recovery value:

- Consider a lightweight run/discovery layer rather than full admin staging.
- Preserve the ability to inspect what was discovered before/after acceptance.
- Avoid rebuilding manual promotion unless there is a concrete need.

### 3. Tests

v1/v2 had tests for:

- DB staging insert.
- URL deduplication.
- promotion to documents and meetings.
- scraper policy defaults.
- CivicPlus date parsing.
- CivicPlus body normalization.
- URL normalization.
- document format detection.
- API auth and stats shapes.
- summary insertion and content extraction in v1.

v3 had no tests until the current draft `unittest` scaffolding.

Recovery value:

- Port parser and DB behavior tests selectively.
- Use the old tests as architecture evidence.
- Do not blindly recreate the admin API tests if admin API remains out of scope.

### 4. Operational Stats/Admin Surface

v1/v2 exposed admin routes for:

- staging queue,
- documents,
- summaries,
- stats,
- bodies.

The product probably does not need an admin app. But the need behind it still exists:
inspect what happened, what is pending, and what failed.

Recovery value:

- Replace admin UI complexity with report artifacts/status commands.
- Preserve the stats questions:
  - how many staged,
  - how many promoted,
  - how many pending,
  - how many errored,
  - how many summarized,
  - how many approved/published.

### 5. CivicPlus Handling

v1/v2 CivicPlus scraper had more behavior than v3:

- source policy loading,
- FERPA flag loading,
- document download and local file save,
- content type aware `detect_format`,
- SHA256 helper,
- FERPA pending log,
- document staging plus promotion,
- richer run summary counts.

v3 kept a simpler parser and direct insert path.

Recovery value:

- Keep v3 simplicity where it helps.
- Recover source policy and richer format detection.
- Consider local document storage only if it materially improves summarization/review.
- Treat FERPA caution as a design constraint even if the private-first product removes
  public publishing.

### 6. BoardDocs Handling

v1 initially parsed attachments more broadly. v2/v3 learned the better rule:

- one document per meeting date,
- prefer minutes if available,
- BoardDocs minutes often appear as attachments on a later agenda,
- parse minutes dates from filenames.

Recovery value:

- v2/v3 BoardDocs behavior appears more mature than v1.
- Port tests around `_parse_minutes_date`, `_is_minutes_exhibit`, and meeting-date grouping.

### 7. Summarization

v1 had tests around content extraction and summary insertion. v2 and v3 evolved the Gemini
path and docx support.

Recovery value:

- Port summary insertion/content extraction tests.
- Keep current Gemini implementation only after dry-run and environment verification.
- Separate "content extraction works" from "model call works."

## What v3 Got Further On

v3 was not a mistake. It got further on the actual near-term product:

- weekly digest code,
- KP Policy Subcommittee alert code,
- APScheduler daily/weekly orchestration,
- lean read-only public/local site,
- SQLite-only simplicity,
- direct private monitoring posture.

Those are closer to the current user need than the v1/v2 admin platform.

The problem is not that v3 is useless. The problem is that v3 removed too much evidence
and source-health machinery while becoming product-shaped.

## Architecture Implication

The best next architecture is probably not:

```text
v3 as-is + tests
```

It is more likely:

```text
v3 product loop + v1/v2 source intelligence + lightweight run evidence
```

That suggests a revised Option B from `architecture-rethink.md`:

- Keep v3's digest/alert/scheduler direction.
- Recover v2's parser tests and source-specific knowledge.
- Add explicit run/source-check records or artifacts.
- Avoid v2's admin CMS and manual promotion unless evidence demands it.
- Use generated reports instead of an admin dashboard for the first useful version.

## Open Questions Before ADR

1. Did v2 ingest more useful current data than v3? Its archived `plainville.db` is larger,
   but the database contents have not yet been inspected.
2. Which old tests still pass, and which encode obsolete architecture?
3. What is inside the source audit spreadsheets that should become current source config?
4. Should "discovered but not accepted" be a DB table, a run artifact, or both?
5. Does private-first monitoring still need FERPA/publication gates, or only source caution?
6. Is local document storage worth recovering for reliability and provenance?

## Recommended Next Step

Before writing more tests or changing code, create an ADR that chooses among these paths:

1. Continue v3 as-is with verification only.
2. Continue v3 product loop but add lightweight run/source-check evidence.
3. Restore v2-style staging/promotion without admin UI.
4. Start a clean v4 using recovered v1/v2 concepts.

The current evidence points toward option 2.

