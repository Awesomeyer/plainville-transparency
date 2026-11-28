# Repeatable Terra runner — completion

November 18, 2026. The authorized local success claim is satisfied: saved PDF → fresh
ChatGPT-authenticated Terra → unedited local meeting snapshot, with runtime and allowance
observations. No scheduler, production database, email, public deployment or daily-pipeline
model change was made.

## Changes

- `pipeline/terra_runner.py`: strict saved-PDF job, stable copied inputs, all-page rendering,
  fixed Terra/low invocation, input-based cache, exclusive output lock, raw output publication,
  per-run artifacts and metrics.
- `pipeline/codex_account.py`: read-only account/auth/allowance requests, credential-free
  projection, reset-aware observed deltas and child API-key variable removal.
- `pipeline/direct_publication_preview.py`: shared atomic snapshot writer.
- `api/automatic_summary.py`: distinct fresh ChatGPT/Codex provenance label.
- `tests/test_terra_runner.py`: 23 fixture tests. Direct-preview tests also distinguish provenance.
- Example job, local runbook and current project/design context updated.

## Demonstration

One real Terra call processed the saved 42-page King Philip packet on November 18 at
19:40 Eastern (November 19 UTC). No Gemini or provider API key was used.

| Observation | Result |
|---|---|
| Model / reasoning | gpt-6.1-terra / low |
| Generation time | 40.265 seconds |
| Input / cached input / output tokens | 114,970 / 9,856 / 1,643 |
| Five-hour allowance used | 73% → 75% |
| Weekly allowance used | 53% → 54% |
| Same-input repeat | Cached; no model or allowance-read call |

These allowance movements are rounded, shared-account observations, not isolated job charges.
Raw output was published intact; no factual acceptance decision was made.

Artifacts: `tmp/direct-publication-preview/terra-runner-20261118/`, run
`79ed004efeb045948d1b51f7c8ea6fbc`. Summary SHA-256:
`ea21c13e009d6aa5c29498f3c8356d1c08bdfa43a8dca918df567e66112b1226`.
Input identity: `2b0ddb241bcad75e226d9bd42b3ad5e8c4a50fb8cda539f6457de53b5647401a`.
Desktop and 390-pixel browser inspection found no observed clipping or horizontal overflow;
`preview.jpg` and `narrow.jpg` preserve those views. The local page is
`http://127.0.0.1:8771/meetings/177` while its server runs.

## Verification and limits

The final full suite passed **311 tests in 20.862 seconds**, including 23 new runner tests.
Collector: `session-2026-11-18-luna-kp-trial.json`, commands 16 (real run), 17 (cache repeat),
and 19 (final full suite). Adversarial cases cover partial/empty/timeout failures, atomic
write/export failures, corrupt storage, concurrent writers, changing source bytes, refused
API authentication, unavailable/invalid allowance data, reset boundaries, and forbidden
mutating account requests. These software checks are not publication fact checks.

Final checks: repository-wide Ruff passed (command 20); raw response equals the published
snapshot, its recorded hash matches, and exactly one real run exists (command 21).
`git diff --check` passed (command 22), with line-ending notices only.

Independent acceptance review remains appropriate before a production integration; this
record does not claim one occurred. A single packet/run does not establish general factual
accuracy or predictable allowance consumption. Input is limited to saved PDFs up to 100
pages; media, source discovery, scheduling, multi-source updates and public integration
remain future work. Next: Greg reviews the local result, then scopes daily integration.
