# Complete King Philip recording pilot results

November 25, 2026. Greg approved continuing to the full-recording pilot and explicitly deferred narrow-screen visual QA. The pilot uses the October 19 full committee meeting and the same local meeting URL as the approved packet summary.

## Software and source checks

GPT-6.2 Sol at medium reasoning implemented the bounded pilot. GPT-6.2 Astra independently reviewed its code and rechecked the fixes. The final full suite passed 326 tests in 42.349 seconds, with output in `tmp/phase2-full-suite.log`. Ruff and the diff whitespace check passed. Astra independently ran 38 focused checks. See the [review](phase2-recording-astra-review.md).

The live TelVue caption probe found no advertised captions and identified media 1052669 as the October 19 King Philip meeting, duration 8,139 seconds. The pilot reuses the local `small.en` fallback transcription. Re-decoding all fourteen saved audio chunks confirmed 8,139.16 seconds. The merged transcript exactly matches the ordered per-chunk outputs with 2,412 segments. Detected speech runs from 00:01:32 through 02:14:45. Processed audio coverage and detected speech are recorded separately.

Local ASR spot checks at 120, 4,000 and 8,030 seconds matched the corresponding topics. Opening names and some closing words remain unreliable. These are machine-assisted alignment checks. They do not establish verbatim accuracy or complete recovery of every spoken word.

The pilot validates the exact full committee packet, recording identity, published duration, ordered chunks and per-chunk segment placement. It retains the prior snapshot and source inputs before generation. A failure preserves the current page. The successful path saves the recording source together with the generated meeting snapshot and retained document sources. Video links use the official player URL and visible manual seek times.

## Completed recording generation

On November 26 at 8:32 a.m. Eastern, both allowance windows exceeded the reserve. Terra
at low reasoning published recording-based coverage at the existing `/meetings/1`
local URL using all 2,412 transcript segments and all 42 packet pages. Generation took
62.532 seconds. The raw response exactly matches the published text. The 1,172-word
summary has 18 video time references, document citations, an official recording source
card, and manual seek instructions.

Five-hour allowance usage moved from 1% to 7% and weekly usage from 13% to 14%, as
rounded shared-account observations. No reserve exception was needed. Run
`b758101f614c4bac97abbb6cc6f9a2be` retains the prior packet-only snapshot, complete
transcript, source metadata, raw output, events, and metrics. Its
`publication-check.json` records the publication/source consistency checks.

The page is `tmp/direct-publication-preview/phase1-real-kp-20261125/meeting-1.html`.
The [output review](phase2-recording-output-review.md) records selected source checks,
timestamp precision issues and ASR uncertainty. Greg reviewed the recording-based page
and approved it on November 26 by saying it looks good. The pilot is accepted with those
documented limitations. Narrow-screen visual QA remains explicitly deferred. The next
planning slice is Phase 3 unattended King Philip operation. Greg deferred expansion to other boards on November 26.

## Earlier reserve deferral

The November 25 attempted real run at 10:51 a.m. Eastern reached the allowance check after preparing all 42 PDF pages and the full transcript. The reading showed 76% used in the five-hour window and 12% used weekly. The approved reserve therefore deferred generation. Run `51c44cdc23404be8bde9ca0a26446c96` under `tmp/direct-publication-preview/phase1-real-kp-20261125/runs/` records the inputs, prompt and deferral. No model generation occurred in that attempt. The packet-only page was preserved until the successful November 26 run.

The November 26 run completed under the normal reserve policy, superseding the pending one-run exception question.

## Evidence locations

- `tmp/phase2-caption-probe.json`
- `tmp/phase2-audio-coverage.json`
- `tmp/phase2-audio-spotcheck.json`
- `artifacts/meetings/kp-2026-10-19/`
- `tmp/phase2-full-suite.log`

## Pilot command

```powershell
$pilotPython = 'C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe'
$env:PYTHONPATH = "$PWD;$PWD\.venv\Lib\site-packages"
& $pilotPython -B -m pipeline.recording_pilot `
  --directory tmp/direct-publication-preview/phase1-real-kp-20261125 `
  --meeting-id 1 `
  --transcript artifacts/meetings/kp-2026-10-19/transcript.json `
  --source-metadata artifacts/meetings/kp-2026-10-19/source.json `
  --audio-validation artifacts/meetings/kp-2026-10-19/audio-validation.json `
  --verification artifacts/meetings/kp-2026-10-19/verification.json `
  --audio-directory tmp/kp-transcription-tools/kp-2026-10-19/audio-chunks
```

The current command is intentionally scoped to this one saved pilot. Full recording acquisition, fresh transcription, daily scheduling, other boards and public deployment retain their later implementation scope.
