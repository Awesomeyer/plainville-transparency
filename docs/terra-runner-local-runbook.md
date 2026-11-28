# Repeatable local Terra runner

November 18, 2026. This opt-in runner converts a saved PDF into a local meeting page through
ChatGPT-signed-in Codex (`gpt-6.1-terra`, low reasoning). It publishes the whole generated
response without factual verification, editorial pass/fail, claim filtering or error
suppression/restoration. The daily pipeline and public site are unchanged.

## Run a job

Requirements: installed Codex CLI already signed into ChatGPT, Python with the project's
dependencies, Poppler `pdftoppm` on PATH, and an unencrypted saved PDF of 1–100 pages.
The runner refuses API-key authentication and removes common provider API-key variables
from its child processes. It does not log in, buy credits or select a fallback model.

From the repository directory, use the existing example job or prepare a separate JSON
job with the same fields. Changing inputs can consume allowance; inspect the job first.
The completed demonstration needs no additional model call.

```powershell
$terraPython = 'C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe'
$env:PYTHONPATH = "$PWD;$PWD\.venv\Lib\site-packages"
& $terraPython -B -m pipeline.terra_runner `
  --job docs/examples/terra-kp-local-job.json `
  --output tmp/direct-publication-preview/terra-runner-20261118
```

The trusted installed Python is used because Windows Application Control currently blocks
the repository's virtual-environment executable. No security settings were changed.

Output must stay under `tmp/direct-publication-preview`. The runner copies the source bytes,
renders every page, saves its prompt and page hashes, and runs Codex read-only with web
search disabled. No recording, transcript or external source retrieval is included.
The source URL is a citation destination, not a fetch instruction.

## Reuse and failures

Identical PDF bytes, job metadata, model, reasoning and prompt version reuse the current
snapshot without another model or allowance-read call. Changed inputs create a new run.
There is no automatic model retry. A lock prevents concurrent writers to one output folder.
If a crash leaves `.terra-runner.lock`, inspect the recorded process and confirm it has ended
before manually removing that lock. Never remove a live runner's lock.

Failed, partial or empty generation leaves the previous snapshot in place. Corrupt existing
storage fails before generation. These are processing/storage checks, not editorial gates.
Successful generation commits the whole response atomically. A later convenience HTML-export
failure does not withdraw the committed snapshot or trigger another model call.

## Review the local page

The completed preview is at `http://127.0.0.1:8771/meetings/177` while its server is running.
To start it again, in a separate terminal with the Python setup above:

```powershell
& $terraPython -B -m api.local_automatic_preview `
  --directory tmp/direct-publication-preview/terra-runner-20261118 --port 8771
```

It binds only to 127.0.0.1 and reads local snapshots. It has no publication or correction
submission action. `meeting-177.html` is also saved beside the snapshot. Stop the terminal
server to close the preview; nothing is scheduled or enabled in production.

## Evidence and allowance

Each `runs/<id>` contains the copied PDF, rendered pages, prompt, job/manifest, raw summary,
CLI events, logs, before/after readings and `metrics.json`. The output folder's `last-run.json`
describes the latest attempted generation; a cache reuse does not replace those metrics.

The read-only Codex account reader records available allowance windows immediately before
and after generation, without saving account identifiers or credentials. Readings are rounded,
account-wide observations: other activity can contribute. Zero movement does not mean zero
consumption. Missing readings remain unknown; changed reset windows are not subtracted.
These are not dollar charges or exact per-job billing measurements.

The demonstrated run took 40.265 seconds for 42 pages. Five-hour usage moved 73→75%, and
weekly usage moved 53→54%. The identical repeat used the cache. See the
[completion record](verification/terra-runner-completion.md) for verification and limits.
