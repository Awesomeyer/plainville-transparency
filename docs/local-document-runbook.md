# Local document processing pilot

Phase 1 uses one manual command to discover documents, generate Terra summaries, save local meeting pages, and report results. It operates on a persistent local copy of the source database. The output directory must be a dedicated directory below `tmp/direct-publication-preview`.

## Run the pilot

On this Windows installation, use the installed Python with the existing project dependencies. The virtual-environment executable is blocked by Application Control.

```powershell
$pilotPython = 'C:\Users\wehme\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe'
$env:PYTHONPATH = "$PWD;$PWD\.venv\Lib\site-packages"
& $pilotPython -B -m pipeline.local_document_run `
  --source-db PATH_TO_SOURCE_DATABASE `
  --output tmp/direct-publication-preview/local-documents `
  --start-date YYYY-MM-DD
```

Choose the activation date before the first run. An optional repeatable `--pilot-meeting-id ID` includes selected older meetings from the source database. Later invocations use the same source path, output directory, and saved activation settings.

The first run backs up the source database through a read-only SQLite connection and imports into `pilot.db` in the output directory. Keep that copy together with `pilot.json` and the saved pages. If it is missing, restore the pilot workspace or use a fresh output directory. Do not copy arbitrary databases into an existing pilot workspace because document IDs may refer to different sources.

The command contacts the official source listings and may generate with `gpt-6.1-terra` at low reasoning through signed-in Codex. It requires more than 25% available in both allowance windows before starting each generation. Missing readings defer generation. Sources remain queued for a later run.

## Read the results

The command prints a JSON report and saves it as `document-run.json`. It lists discovery results, completed items skipped, published pages, allowance deferrals, coverage gaps, ambiguous associations, and failures. `failures.json` holds the small amount of state used for the approved next-day retry policy.

Completed document IDs are stored with each meeting snapshot. New documents can update the same meeting page. Replacement detection and a new cache system are deferred. Source PDFs or saved agenda text, raw responses, and basic run records are retained under `runs/`.

Open the exported `meeting-ID.html` files for a saved view. The read-only local preview can serve the snapshots through the existing entry point.

```powershell
& $pilotPython -B -m api.local_automatic_preview `
  --directory tmp/direct-publication-preview/local-documents --port 8771
```

The preview binds to loopback. Its index lists available meeting pages. Stop its terminal process to stop the preview.

## Reproduce the offline demonstration

```powershell
& $pilotPython -B -m tests.rehearse_phase1 `
  --output tmp/direct-publication-preview/phase1-new-demo
```

Choose a fresh directory. The rehearsal uses synthetic listings, saved synthetic responses, simulated allowance readings, and real PDF rendering. `rehearsal.json` records the initial publication, duplicate rerun, failed update, same-day retry hold, and next-day recovery. The pages are workflow demonstrations and do not establish summary accuracy on real meeting materials.

## Resolve an interrupted writer

An existing `.terra-runner.lock` causes the command to stop. Inspect its recorded process ID and confirm the writer has ended before manually removing a stale lock. Avoid overlapping commands using the same output directory.

Scheduling, operational email delivery, full-recording processing, and public deployment enter in their later approved phases.
