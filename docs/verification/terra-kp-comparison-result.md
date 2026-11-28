# Terra versus Luna — saved King Philip packet, November 18, 2026

Greg explicitly authorized one Terra comparison following the Luna trial. Both runs used
ChatGPT-signed-in Codex, low reasoning, the exact same prompt bytes, and the identical 42
144-DPI page images. Neither model was given the other's output or the observed mistakes.
The read-only child removed API-key environment variables and made no tool calls.

| Observation | GPT-6 Luna | GPT-6.1 Terra |
| --- | --- | --- |
| Elapsed time | 46.47 seconds | 39.56 seconds |
| Words | 1,240 | 906 |
| Topics | 7 | 7 |
| Input tokens reported | 115,912 | 116,537 |
| Cached input tokens | 11,648 | 12,288 |
| Output tokens | 2,031 | 1,639 |
| Reasoning-output tokens reported | 0 | 0 |

These are one-run observations, not latency benchmarks or measurements of Plus allowance.
Different cached-input amounts and output lengths affect the comparison. No API-key billing
was invoked; actual subscription/credit consumption in dollars was not measured.

## Findings

Terra is the stronger choice **on this packet**, based on the points examined:

- On the handwritten trip form (PDF p. 9), Terra correctly says four chaperones, two still
  unnamed. Luna says four with one named and two TBD, missing the second named chaperone.
- Terra separates The Education Cooperative's enrollment and finances (PDF pp. 29–30) from
  Bi-County Collaborative's report. Luna groups those pages under BICO and attributes TEC's
  starting enrollment of 113 versus 112 in the prior year to BICO. The original p. 29 image
  identifies TEC unambiguously.
- Terra leads with substantive budget information, clearly explains that the 81% measure
  includes encumbrances rather than just money already paid, and stays within the requested
  700–1,100-word range. Its description of the negative available balance matches the table
  already inspected on p. 40. Both distinguish October 5 draft-minute actions from October 19.
- Both provide page-linked sources and avoid invented video timestamps. Terra explicitly
  notes that the scheduled MCAS presentation's supporting material is absent from this packet.

This is a qualitative comparison with limited source spot-checks, not a complete factual
review, an accuracy rate or a per-summary publication gate. Terra's entire response was left
unchanged. No verifier, claim filtering, suppression or restoration functionality was added.
The favorable comparison does not prove that Terra is error-free or always the best model.

## Artifacts and verification

Terra's actual raw output, prompt, manifest, CLI events, stderr, timings/usage, snapshot,
HTML and screenshot are under `tmp/direct-publication-preview/terra-kp-20261118/`.
`terra-summary.md` is the unedited model response; `comparison.json` records exact matching
inputs, output hashes and measured results. `proof.json` records seven sections and the
unchanged raw response. Its section counter was corrected to count Terra's level-three
headings; no model rerun or prose modification was involved.

The evidence collector remains `session-2026-11-18-luna-kp-trial.json` in this directory,
covering both model runs. Command 9 is Terra's actual successful execution. The comparison
script checks byte-identical prompts, all 42 image hashes, exit codes, and raw-output equality
with each preview snapshot. Browser inspection confirmed the fresh-Terra label, source links
and no horizontal overflow at an 836-pixel viewport. External links were not fetched.

No product code changed for Terra. Only trial preparation/run/build/comparison scripts,
saved private artifacts and continuity notes were added. The existing rendering code already
supports fresh Codex output. Unit tests were not repeated for unchanged product code;
the preceding generation-mode slice had 19 passing focused tests. Independent acceptance
is not claimed.

Terra preview: `http://127.0.0.1:8770/meetings/177` while the local server runs. Luna's
preview on port 8769 and the original replay on 8768 are preserved.

## Recommendation and boundary

Recommend Terra over Luna for this document-heavy summary task based on this comparison.
Greg has not yet selected it as the production default. Next: review the Terra result and
decide whether to adopt it for the local generation path. No further model calls are
pre-authorized, and no daily-pipeline integration or public activation was performed.

The source PDF, live database, production generator, scheduler, digest and earlier outputs
are unchanged. No Gemini call, external source retrieval, media processing, email, paid
OpenAI API invocation, deployment or live publication occurred.
