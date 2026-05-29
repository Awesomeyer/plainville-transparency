# Architecture Rethink

## Why This Exists

The project should not assume that v3 is the right architecture just because it is the
latest prototype.

The current v3.5 verification-first idea came from a reasonable instinct: before adding
features, prove what works. But that still treats the v3 architecture as the base system.
This document steps back and asks whether that is actually the right base.

## Product Need

The real product is not "a scraper project" or "a public transparency site."

The product need is:

```text
Help one person reliably notice and understand important Plainville/KP civic activity
without manually checking every source.
```

Near-term outputs:

- Sunday private digest.
- Same-day high-signal alerts.
- Priority-source health confidence.
- Clean source-backed summaries that could later support a public site.

## Architecture Decision Criteria

The best architecture should optimize for:

- Trust: can I tell what was checked, what changed, and what failed?
- Low maintenance: can this run without constant babysitting?
- Source fit: can it handle BoardDocs, CivicPlus, and King Philip without pretending they
  are the same source?
- Local-first usefulness: can it produce value before hosting or public deployment?
- Reviewability: can an AI agent and a human inspect each run without spelunking through
  code?
- Recoverability: if one source or phase fails, can the rest of the loop still be reviewed?
- Future compatibility: can summaries and provenance later feed a public website if useful?

## Candidate Architectures

### Option A: Continue v3 With Verification Layer

Shape:

- Keep SQLite.
- Keep source-specific scraper scripts.
- Keep summarizer, digest, alert, scheduler, and local FastAPI site.
- Add tests, health reports, dry-runs, and demo artifacts.

Why it might be right:

- The product surface is already close to the private-first need.
- Source-specific scraper behavior is already encoded.
- SQLite is enough for a single-user local monitoring system.
- Fastest path to proving whether the existing pipeline can produce value.

Risks:

- Current code may encode accidental assumptions from earlier prototypes.
- The DB schema may be too document-centric and not run-centric enough.
- Digest/alert behavior may be bolted onto scraping rather than designed around review.
- Continuing v3 may quietly preserve design mistakes because they are already implemented.

Best evidence to collect:

- Can v3 generate a useful dry-run digest from current DB state?
- Can it explain source freshness clearly?
- Can tests cover the DB/status layer without fighting the architecture?
- Are missing Select Board / Planning Board records a scraper issue, a command issue, or a
  schema/source-model issue?

### Option B: Keep v3 Scrapers, Rebuild Around Run Records

Shape:

- Preserve scraper parsing knowledge.
- Introduce an explicit run model:
  - source checks
  - discovered meetings
  - discovered documents
  - source failures
  - generated outputs
- Make status, digest, and alerts read from run evidence rather than infer health from
  document recency alone.

Why it might be right:

- The user cares about "were priority sources checked?" not just "are documents present?"
- Failure alerts need first-class source-check records.
- Run artifacts would make agent review much easier.
- It avoids a total rewrite while fixing the main observability gap.

Risks:

- More schema and orchestration work before the first useful digest.
- Could drift toward v2 complexity if every uncertainty gets a table.
- Requires careful migration or parallel tables.

Best evidence to collect:

- Does the current status command feel too inferential because there is no run log?
- Do dry-runs need source-check records to be trustworthy?
- Can a minimal `source_runs` table solve the trust gap without reintroducing a CMS?

### Option C: Digest-First Local Report Generator

Shape:

- Treat the Sunday digest/report as the primary product.
- Scrapers produce normalized source snapshots or lightweight JSON artifacts.
- A report builder reads snapshots/DB records and emits a Markdown/HTML digest.
- Email and website become secondary adapters.

Why it might be right:

- The most important output is a digest worth reading.
- Markdown artifacts are easy for humans and agents to review.
- It avoids prematurely optimizing around a web app.

Risks:

- May underinvest in deduplication and source history.
- Could make the DB feel incidental even though history matters.
- Alerts still need stateful deduplication.

Best evidence to collect:

- Would a generated digest artifact answer most current needs?
- Does the website currently add value, or is it a distraction?
- Can alert deduplication remain simple without a richer DB model?

### Option D: Start A v4 Clean Architecture

Shape:

- New repo or clean branch.
- Design schema and command surface from the product need first.
- Port only scraper/source lessons and selected tests.

Why it might be right:

- Avoids inherited complexity and accidental design.
- Lets run evidence, digest shape, alerts, and source health be first-class from day one.

Risks:

- High chance of repeating the prototype loop.
- Slower path to a working digest.
- Existing scraping knowledge may get lost or reimplemented poorly.
- "Clean start" can feel productive while delaying proof.

Best evidence to collect:

- Is v3 so hard to test or explain that it blocks verification?
- Are the desired v3.5 outputs awkward to express with the current schema?
- Would a new design materially reduce complexity, or just move it around?

## Recommended Decision Process

Do not choose by vibes. The first architecture review is recorded in
`docs/adr-001-v3-5-architecture.md`.

The review process was:

1. Map the current v3 architecture.
2. Identify which product needs are first-class, bolted on, or missing.
3. Read `docs/prototype-architecture-inventory.md` and inspect whether v1/v2 contain
   tests, source maps, or design choices worth recovering.
4. Decide between:
   - continue v3,
   - reshape v3 around run records,
   - digest-first report generator,
   - clean v4.
5. Record the decision in an ADR before changing runtime behavior.

## Decision

The accepted next path is a refined Option B:

```text
keep v3's digest/alert/scheduler product loop, recover v1/v2 source intelligence and
parser tests, and make run/source-check evidence first-class enough that source health is
proven rather than inferred
```

See `docs/adr-001-v3-5-architecture.md` for the decision record.

## Immediate Stop Rule

Pause further runtime behavior changes until the ADR-guided verification path is in
place.

Allowed work before source behavior changes:

- Documentation.
- Read-only architecture inventory.
- Comparing v1/v2/v3 structure.
- Listing existing tests and reusable scraper knowledge.
- Porting selected tests.
- Repairing the local Python/uv environment.
- Designing the minimal run/source-check evidence layer.

Disallowed work before that evidence layer is designed:

- Changing scraper behavior.
- Changing summarizer behavior.
- Changing digest or alert behavior.
- Extending the DB schema.
- Building new product features.
