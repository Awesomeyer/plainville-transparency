# Direct local publication slice — November 18, 2026

Greg authorized the local prototype with `autonomous-prototype-loop: Proceed` after the
generate → publish proposal. Goal: demonstrate a generated summary becoming visible at
one stable local meeting URL immediately, without a human action or editorial pass/fail gate.

Reuse the existing summarizer and meeting-page presentation. Use saved source material and
an explicitly labeled saved-response replay; no model, source, media or email calls. A local
snapshot is separate from the existing human-gated schema and loader. Public production
routes, database, scheduler and digest remain unchanged. Preserve prior uncommitted work.

Expected behavior: generated text is stored/displayed whole with source links, AI disclosure
and publication/update time. A later generated result replaces the local summary at the same
URL without checks or approval. No claim filtering or error suppression/restoration machinery.

Failure/boundary cases: empty/failed generation produces no new snapshot; failed writes
preserve the prior file; unsafe HTML is rendered safely; output stays under the local preview
tree; no fake human approval; no generation or writes from HTTP reads. Technical input/storage
handling is not factual verification. Test that uncertain/unsupported-looking prose still appears.

Evidence: focused regression and adversarial tests, existing suite/template regressions,
Ruff/diff checks, saved local page and snapshot, and visual inspection if the browser permits.
Do not claim a fresh AI generation, factual verification, public publication or live enablement.
