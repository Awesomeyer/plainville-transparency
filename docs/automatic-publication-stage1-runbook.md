# Offline automatic-publication rehearsal

**Deferred by Greg, November 18, 2026.** This runbook documents saved prototype work;
it is not an instruction to continue development, run further trials or enable this engine.
Automatic publication remains the goal under the revised
[direct publication design](automatic-publication-design.md), without verification/pass-fail
gates, claim filtering or error suppression/restoration. This prototype is not a prerequisite.

Stage 1 only. These are synthetic decision checks, not a source-verification service.
No board qualifies for production from this rehearsal. Production loaders, contracts,
human actions, database, scheduler and digest are unchanged.

## Repeat the demonstration

From the repo root, choose a **new** ignored output directory:

```powershell
.\.venv\Scripts\python.exe -B -m tests.rehearse_automatic_publication_trial `
  --output tmp/automatic-publication-trial/my-new-rehearsal
```

Open the resulting `index.html` locally. `report.json` lists 20 cases, expected included
claims, withheld reasons and notification counts. Three additional board cases demonstrate
the same mechanics for all four initial boards; they do not qualify their real sources.
The saved October 19 KP comparison reuses the packet and reviewed budget facts only.
It checks the packet's saved byte hash and records hashes of the saved review/page.
It neither fetches nor re-verifies the original evidence. Recording bytes/retrieval time
remain unknown. Missing pilot files are reported as a gap, never a successful comparison.

## Input and output

`pipeline/automatic_publication_trial.py` defines strict, extra-field-forbidden Pydantic
models. Required fields have no inferred factual defaults. Input schema can be inspected
with `Request.model_json_schema()`; fixtures live in `tests/trial_test_support.py`.
Checks must be explicitly `synthetic`, bind the candidate, sources, coverage, incidents,
policy and checker identity, and include per-claim excerpts/context and explicit check gates.
Unknown/missing fields, forged approval fields, changed input bindings, duplicate identities
and duplicate JSON keys are rejected. Limit: 100 claims per candidate.

For a saved JSON request (such as a demo event's `request.json`):

```powershell
.\.venv\Scripts\python.exe -B -m pipeline.automatic_publication_trial `
  PATH-TO-REQUEST.json --run-dir tmp/automatic-publication-trial/my-new-run
```

The engine writes only below this repo's ignored `tmp/automatic-publication-trial/` tree.
Each run belongs to one board/date/session. Each numbered event contains `manifest.json`,
`coverage.json`, `candidate.json`, `checks.json`, `decision.json`, `exceptions.json`,
`metrics.json`, private `preview.html` and `search.html`, plus replay/state/seal evidence.
New material notifications produce recipient-free `.eml` files. No SMTP/digest sender is
imported. Delivery is absent by construction. Cost, usage and discovery delay stay unknown.

The event directory commits inputs, state and outputs together by rename. A separate atomic
`head.json` detects missing tail events. Every history load recomputes decisions and compares
all saved outputs and hash links. An interruption before rename leaves no eligible event.
An interruption after rename but before head update fails closed on reading; retry may
finalize exactly one complete, fully verified pending event. Same action and same input
returns the existing event; changed input cannot reuse an action ID. Brief Windows rename
denials get bounded retries; persistent denial is reported.

Never edit generated artifacts to alter a decision. Submit a new uniquely identified request
with fresh synthetic checks. Hashes detect inconsistent local artifacts, not malicious
rewriting of the entire history and head by someone with filesystem write access. There is
no authentication, signing, external trust anchor or tested machine-power-loss durability.

## Behavior and limits

- Unchecked, unsupported or unresolved claims are withheld with transitive dependencies.
  Headline/overview claims require explicit dependencies; they are omitted when those fail.
  This engine does not rewrite natural-language summaries or infer undeclared dependencies.
- Agenda/packet evidence cannot establish an outcome. Outcome, visual and calculation gates
  must pass explicitly. Stage 1 exercises supplied synthetic outcomes, not semantic truth.
- Valid independent earlier coverage survives a rejected new candidate only while its source,
  policy and checker identities still match. Changed identities require fresh checks.
- Material incidents quarantine affected IDs and their cited sources; dependent claims also
  disappear. Independent sources may remain. Source-level quarantine is conservative and
  can withhold other claims from the same source. Renaming a claim cannot restore it.
  Neither a later draft nor incident resolution clears quarantine; restoration is unimplemented.
- Detail and search use one filtered visible state. No withheld claim text/private check
  excerpts appear in them or email previews. Text/attributes are HTML-escaped; links use the
  existing official-source allowlist. Coverage gaps and the private-trial label stay visible.
- Stable meeting/source/category incident IDs survive retries. Only changed affected scope,
  decision evidence, required action or resolution creates another email preview. Timestamp,
  locator wording and attempt count alone do not. Source-failure cases exercise the proposed
  three-consecutive-observations/24-hour rule using a fake clock; this is not an approved SLA.

## Verification and next gate

Focused tests: `python -B -m unittest tests.test_automatic_publication_trial`.
Full regression, Ruff and diff results are captured under `docs/verification/`.
Browser policy blocked this session's local preview navigation; structural artifact checks
are not visual/accessibility acceptance. No fresh visual inspection is claimed.

Independent acceptance review is appropriate before Stage 2. Stage 2 still requires a concrete
brief selecting real meetings, source/media access, verification backend, budgets and permitted
external calls. This implementation does not authorize it, email delivery, real publication,
production evidence/schema changes, a live migration or deployment.
