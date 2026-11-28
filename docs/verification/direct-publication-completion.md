# Direct publication local completion — November 18, 2026

## Result

The authorized local success claim is satisfied: the existing summarizer's response is
published directly to a local snapshot and shown at `/meetings/177` using the existing
meeting template. No approval, factual verification, editorial pass/fail decision, claim
filtering or suppression/restoration machinery is invoked. A new response replaces the
whole summary at that URL. Index/search read the same current snapshot.

The saved October 19 KP example is
`tmp/direct-publication-preview/kp-20261118-final/meeting-177.html`; `proof.json` records
saved-response replay, no new AI call and no live publication. PDF/video/state-table links
and manual seek times from the saved pilot are retained. The example is partial coverage.

## Files

- `pipeline/direct_publication_preview.py`: existing summarizer replay adapter, direct
  atomic snapshot write and saved HTML export.
- `api/automatic_summary.py`: separate local storage shape and shared-template presentation.
- `api/local_automatic_preview.py`: opt-in read-only loopback preview, index and search.
- `api/templates/public_meeting.html`: automatic status/raw Markdown branch while retaining
  the existing human-publication presentation.
- `tests/test_direct_publication_preview.py`, `tests/rehearse_direct_publication.py`:
  behavioral/adversarial tests and saved-source demonstration.
- Design, README, AI context and `docs/direct-publication-local-runbook.md`: current scope,
  saved example, execution instructions and next action.

## Verification

Captured evidence: `session-2026-11-18-direct-publication.json` in this directory.

- Command 2: original 16 focused tests passed.
- Command 5: first full suite exited successfully; captured logging was truncated before
  its final summary. This is not the final count evidence.
- Command 6: 286 tests ran with eight failures because the verification command disabled
  logging that existing tests assert. This was a runner error, not a product-code correction.
- Command 7: corrected runner preserved logs in `tmp/direct-publication-regression.log`;
  **287 tests passed in 32.952 seconds**, including the final 18 direct-prototype tests.
- Ruff and diff check results are recorded in the same capture.
- Desktop and 390-pixel browser inspection completed. No observed clipping or horizontal
  overflow; the narrow DOM reported document width 375 within viewport width 390. Local
  search for MCAS returned this meeting and its link reopened the current summary.
- Screenshots are beside the saved example: `desktop.jpg`, `summary-desktop.jpg`, `narrow.jpg`.
  External source destinations were not fetched or re-reviewed in this slice.

The initial repo-local Python launch was blocked by Windows Application Control. Verification
used the installed trusted Python with the documented repo/site-packages PYTHONPATH pattern.
No security settings were weakened. FastAPI tests used loopback outside the sandbox.

The final replay command ran successfully and its proof was inspected. Its collector record
was overwritten by an overlapping pending suite capture; the final replay is therefore
supported by tool output and `proof.json`, not claimed as an observed command in the capture.
Subsequent evidence operations were serialized.

## Limits and next step

This is a saved-response replay, not fresh AI generation or factual verification. It is a
single-writer local snapshot example, not production persistence or scheduler integration.
The live database, production loader/human workflow, digest, scheduler and external services
are unchanged. No email, media processing, deployment or real public publication occurred.

Independent code review is appropriate at this phase boundary; none is claimed here. This
is software review, not a factual verification gate for future summaries. Next: Greg reviews
the working example, then separately scopes live generation/publication integration.
