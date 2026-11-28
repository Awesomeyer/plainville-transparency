# ADR 001: v3.5 Hybrid Architecture

> Current-state note (2026-09-05): the scheduler now checks for unsent private digest items
> daily. ADR 003 adds a separate public meeting-record layer while preserving this private
> product loop. Weekly/Sunday language below records the earlier product direction.

## Status

Accepted for the next implementation pass.

## Context

The Plainville Transparency prototypes explored different directions:

- v1 carried the richest civic/source intelligence: source audits, source metadata,
  review gates, OML/PRR ideas, local document storage, and a public transparency posture.
- v2 made the ingestion pipeline more concrete: staging, promotion, parser tests, admin
  stats, summary review, and a working local/public app shape.
- v3 removed much of that machinery and got closer to the current product need: a private
  weekly digest, KP Policy Subcommittee alerting, scheduler, SQLite-only local operation,
  and a lean read-only site.

The mistake would be to treat v3 as correct just because it is latest. The opposite
mistake would be to restart as v4 and lose the working product loop again.

The current product need is:

```text
Help one person reliably notice and understand important Plainville/KP civic activity
without manually checking every source.
```

Near-term success means:

- a Sunday private digest worth reading,
- same-day high-signal alerts,
- confidence that priority sources were checked,
- clean source-backed summaries that could later feed a public site.

## Decision

Adopt a v3.5 hybrid architecture:

```text
v3 product loop + v1/v2 source intelligence + lightweight run/source-check evidence
```

Keep v3 as the active working base for now, but do not preserve v3’s current architecture
unchanged. The next implementation pass should reshape it around explicit evidence that
priority sources were checked.

## Keep From v3

- SQLite as the local data store.
- Source-specific scraper modules for CivicPlus, BoardDocs, and King Philip.
- Weekly digest direction.
- KP Policy Subcommittee alert direction.
- Scheduler direction.
- Lean read-only local site.
- Auto-published summaries for the private-first workflow.
- Simple command-line operation.

## Recover From v1/v2

- Source audit/source inventory thinking.
- Parser and DB tests, especially:
  - CivicPlus date parsing and body normalization.
  - URL normalization.
  - document format detection.
  - BoardDocs minutes-date parsing.
  - DB insertion/deduplication behavior.
  - summary insertion/content extraction behavior.
- Source policy concepts:
  - rate limit,
  - user-agent,
  - robots/auth caution,
  - per-platform notes.
- The distinction between "discovered by a source check" and "accepted into documents."
- Operational stats questions from the admin surface:
  - checked,
  - discovered,
  - inserted,
  - skipped,
  - failed,
  - summarized,
  - alerted.

## Add In v3.5

Add the smallest useful run/source-check evidence layer. It may be a DB table, generated
run artifact, or both, but it must answer:

- Which priority sources were checked?
- When were they checked?
- Did the check succeed, fail, or partially succeed?
- How many meetings/documents were discovered?
- How many records were inserted or skipped?
- What error, if any, needs attention?

The current status command should eventually read from this evidence instead of inferring
health only from document recency.

## Do Not Restore By Default

- Full v2 admin CMS.
- Manual approval/promotion queue.
- API-key admin surface.
- PostgreSQL support.
- Public deployment.
- PRR management workflow.
- OML compliance engine.
- Recording/transcription pipeline.
- Clean v4 rewrite.

These can be revisited only if the private monitoring loop cannot become trustworthy
without them.

## Consequences

This decision means the next implementation work should not be random v3 hardening. It
should proceed in this order:

1. Repair the Python/uv environment enough to run tests.
2. Port the highest-value v1/v2 tests into the active repo.
3. Define the minimal run/source-check evidence model.
4. Make the status command report from that evidence.
5. Verify dry-run digest and alert behavior.
6. Only then change scraper, summarizer, digest, or alert behavior.

It also means some current draft tests may need to be revised. Tests that only validate
v3’s direct document insert path are useful, but they are not the final architecture
boundary if a run/source-check layer is added.

## Revisit Triggers

Revisit this ADR if:

- The minimal run/source-check layer grows into an admin CMS.
- v3’s current schema makes source-check evidence awkward or brittle.
- v2’s old tests reveal that the current v3 scrapers lost important source behavior.
- The private digest cannot be made useful without a digest-first artifact architecture.
- A clean v4 would demonstrably reduce complexity after source lessons are captured.
