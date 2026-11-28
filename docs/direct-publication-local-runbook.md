# Direct automatic-publication local prototype

Implements the [November 18 design](automatic-publication-design.md) as a private local
example. The whole generated response becomes visible without approval, factual verification,
claim filtering or suppression/restoration. It uses the existing summarizer and meeting-page
template. The earlier Stage 1 decision engine is not imported or required.

## Review the example

Saved page: `tmp/direct-publication-preview/kp-20261118-final/meeting-177.html`.
Local app: `http://127.0.0.1:8768/meetings/177` while its preview server is running.
Screenshots: `desktop.jpg`, `summary-desktop.jpg` and `narrow.jpg` beside the page.

The source is the saved October 19 King Philip packet. The model-response adapter replays
the existing private pilot's presentation excerpt, including its PDF/video/state-table links.
This demonstrates the existing summarizer's prompt/response path and direct publication
mechanics. It makes no new model call and does not generate a new factual account. The
partial saved response and its limits are explicitly labeled on the preview.

`meeting-177.json` contains the summary, original source hash, model name, replay mode,
generation/publication times and an input identity. There are no claim decisions, checks,
human attestations, approval states, withdrawal or restoration actions. The snapshot's
presence makes it visible locally; generation does not wait for another action.

## Repeat locally

On this machine use the installed trusted Python with the repo/site-packages on PYTHONPATH.
Windows Application Control currently blocks the repo-local `.venv/Scripts/python.exe`.

```powershell
$env:PYTHONPATH = "$PWD;$PWD\.venv\Lib\site-packages"
$previewPython = 'C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe'
& $previewPython -B -m tests.rehearse_direct_publication `
  --output tmp/direct-publication-preview/my-new-example
& $previewPython -B -m api.local_automatic_preview `
  --directory tmp/direct-publication-preview/my-new-example --port 8768
```

The demonstration command requires a fresh directory. The generic saved-file command is
`python -B -m pipeline.direct_publication_preview --help`. It accepts a saved source and
saved response plus meeting metadata. Supplying changed response text publishes the whole
replacement at the same meeting ID/URL. Exact repeated inputs return the existing snapshot.

The preview server binds to 127.0.0.1, exposes read-only meeting/index/search pages and
collects no corrections or other submissions. Stop it with Ctrl+C. The exported HTML is
a convenience copy; the local app always reads the current JSON snapshot.

## Technical boundaries and limits

- Writes are confined to `tmp/direct-publication-preview/`. The live database, public loader,
  human-action workflow, private digest, scheduler and production app are untouched.
- New snapshots use one atomic replace. Empty/failed generation or failed storage produces
  no new visible result. Existing content is not fact-checked or suppressed by these cases.
- Snapshot shape/date/meeting ID handling and safe Markdown rendering are ordinary software
  protections, not editorial evaluations. Uncertain or unsupported-looking prose still appears.
- Generated links/text use the existing safe rendering helpers. No link is fetched for review.
- No network/model client, scraping, media processing, email transport or live publication is
  provided by this prototype. Public HTTP never imports or executes the generation pipeline.
- This is a single-writer local example, with no production storage migration, concurrency
  coordination or operational retry policy. Saved-response reuse proves no new model quality.
- The template retains the existing human-publication display for existing records. Only the
  prototype's separate snapshot uses the automatic-publication label.

The user-facing success claim is satisfied locally when the saved response appears at the
meeting URL without a separate approval/verification step. Software tests prove that flow;
they do not certify factual accuracy or become a future publication pass/fail gate.
Independent code review remains appropriate at this phase boundary. Next: Greg reviews the
working example before separately scoping any live generation/publication integration.
