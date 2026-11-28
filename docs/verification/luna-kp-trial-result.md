# GPT-6 Luna saved-packet trial — November 18, 2026

## Actual run

Greg requested a trial using his existing ChatGPT Plus account rather than a paid model API.
The installed Codex CLI reported `Logged in using ChatGPT`; its model catalog listed
`gpt-6-luna`. One invocation explicitly selected that model with low reasoning, ignored user
configuration, used a read-only sandbox, and removed model API-key variables from the child
environment. No alternative model or Gemini fallback was invoked.

All 42 pages of the saved October 19 King Philip agenda/exhibit PDF were rendered at 144 DPI
and attached as ordered images (about 13.4 MB). Source SHA-256:
`f0bfcf97237bd01c51ea62e1cc04290bb401fd50e87298d80ddcc8bad8f1cfee`.
The prompt limited the run to these images; no recording, transcript, earlier pilot response
or external retrieval was provided. The CLI events show no tool calls.

- Elapsed time: **46.47 seconds**; exit code 0.
- Output: **1,240 words, seven topic sections**, with PDF-page links.
- Usage reported by Codex: **115,912 input tokens**, of which **11,648 cached**;
  **2,031 output tokens**, zero reported reasoning-output tokens.
- Authentication: ChatGPT subscription. No API key billing was invoked. These token numbers
  do not establish a dollar cost or the percentage of Plus allowance consumed.

## Deliverables

All trial artifacts are under `tmp/direct-publication-preview/luna-kp-20261118/`:

- `luna-summary.md`: the actual, unedited final model response.
- `prompt.txt`, `manifest.json`, `pages/`: exact prompt and ordered inputs.
- `events.jsonl`, `stderr.log`, `run-result.json`: actual execution evidence and usage.
- `meeting-177.json`, `meeting-177.html`, `site.css`, `preview.jpg`: private page using the
  existing layout. Source text was not rewritten or claim-filtered.
- `proof.json`: response hash, unchanged-output assertion, observed limits and preview paths.

The local read-only preview is `http://127.0.0.1:8769/meetings/177` while running. The older
replay example on port 8768 and its files were preserved.

## Observed strengths and limits

The response covers the agenda, October 5 draft minutes, proposed Dominican Republic trip,
both school improvement plans, BICO's quarterly report and the district budget. It clearly
distinguishes prior-meeting actions from October 19 scheduled items. Its budget totals match
the readable table inspected on PDF p. 40. No video timestamps were invented.

One clear handwritten-detail error was observed on PDF p. 9: Luna says four chaperones with
one named and two TBD. The form names Rachel Faris and Nicholas Grabacky, plus two TBD.
The response was intentionally left unchanged. Luna also noted reading difficulty with
some small print, and exceeded the prompt's suggested 700–1,100-word range.

This was a limited source spot-check to assess the trial, not a complete factual review or
an automatic publication gate. One known error cannot establish an overall error rate, and
one packet cannot establish that Luna is the cheapest adequate default for every source.
This trial supports its usefulness for an inexpensive first draft while exposing a handwriting
weakness. No suppression, restoration, verifier or claim-filter system was added.

## Implementation and verification

`api/automatic_summary.py` now recognizes `codex-chatgpt` as a separate local generation
mode and labels fresh output accurately instead of calling it a saved-response replay.
`tests/test_direct_publication_preview.py` covers that distinction. Temporary preparation,
run and page-build scripts are retained under `tmp/`; there is no unattended Codex adapter
or scheduler integration.

The collector at `session-2026-11-18-luna-kp-trial.json` records preparation, actual Codex
execution, preview construction and focused verification. The raw-summary hash is preserved
in `proof.json`; the page receives the identical summary. Browser inspection confirmed the
fresh-model label, readable content, source links and no horizontal overflow at an 836-pixel
viewport. No external citation link was fetched. Independent code acceptance is unperformed.
All **19 focused preview tests passed**. Ruff and diff check results are in the same capture;
the full suite was not rerun for this narrow generation-mode addition.

## Boundary and next action

Subsequent update: Greg authorized the Terra comparison. See
`terra-kp-comparison-result.md`. It also identified a second Luna issue: TEC's starting
enrollment was attributed to BICO. The original Luna response remains unchanged.

The requested trial succeeded and a fresh summary is available for Greg's review. The source
PDF, live database, production workflow, digest and scheduler were not changed. There was no
email, media download/transcription, Gemini call, paid OpenAI API call, deployment or public
publication. No second model run or automatic retry was needed.

Next: Greg reviews the raw Luna output and decides whether to use Luna for this workload or
authorize a comparison with a stronger visual model. Do not switch the production generator
or add factual verification gates based on this trial alone.
