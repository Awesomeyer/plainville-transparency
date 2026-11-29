# ChatGPT Sites hosting — private preview

Selected by Greg on November 29, 2026 after reviewing the published allowance and costs.

- Site URL: https://plainville-kp-meetings.wehmeyer-greg.chatgpt.site
- Site ID: `appgprj_6b0c790a2f208191ae3ba549799e73cf`
- Access: owner-only, checked before private deployment; no groups. Public access was not enabled.
- Version: `appgprj_6b0c790a2f208191ae3ba549799e73cf~appgver_68a04263ed248191a99d97e67edc4b3f`
- Deployment: `appgdep_6b0c7c1ea4ec8191982cc8acac9e5866`, succeeded.
- Sites source commit: `466c3e7e4761b94f48f83a89edf57cbeac4cd327`.
- Sites checkout: `sites/kp-preview`, a separate helper-managed source repository ignored by the parent repository.
- Manifest: `sites/kp-preview/.openai/hosting.json`, persisted immediately after Site creation. Reuse this identity; do not create another Site for later updates.

## What is hosted

A static export of the reader pages: homepage, the prepared October 19 meeting page,
search and correction page. `scripts/export_kp_site.py` exports the prepared KP snapshots
and upcoming meeting metadata. Search and correction meeting context run in the browser
using `api/static/kp-hosted.js` and a public-content-only search index.

The initial deployment was static. The current small Worker has one R2 storage binding
(`BUCKET`) for the atomic reader bundle and no D1 database, private connector or tunnel.
Only reader HTML/CSS/JavaScript and summary search data are uploaded. Local databases,
transcripts, source metadata, recording media, credentials and processing logs are excluded.

The correction email address is still unconfigured and no reports are collected.
This is a private hosted preview; public release, phone-readability QA and runner logging
remain deferred. The Site requires signing in with the owning ChatGPT account.

## Updating the hosted copy

The existing `King Philip Meeting Pages` Windows task now uploads saved reader coverage
after a successful local run, including a completed-day no-op. No second processing job,
model call or cloud schedule is involved. The live task was exercised on November 29 and
returned 0 with matching hosted readback. See `docs/verification/kp-sites-updater-2026-11-29.md`.

Publishing is enabled by `hosted-site.json` in the selected preview directory. Setting its
`enabled` value to false disables only hosted updates. The schedule remains 08:00 Eastern
daily plus current-user logon catch-up. Publication is after the local run completes.

`scripts/publish_kp_site.py` exports under the existing process-held writer lock, sends a
bounded reader bundle to `/__coverage/upload`, and verifies `/__coverage/status`. A single
atomic R2 replacement preserves the prior hosted bundle if validation or writing fails.
Identical content is acknowledged without rewriting storage. Publication errors produce a
nonzero task result and the latest `kp-site-publish-report.json`; the next successful local
daily run retries from saved output without regenerating summaries.

Sites service access and the narrower upload secret are stored in Windows current-user
encrypted form at `%LOCALAPPDATA%\PlainvilleTransparency\kp-sites-auth.clixml`. The
scheduled account can decrypt them without this chat. Secrets are absent from source,
task arguments, browser assets and reports. `KP_UPLOAD_TOKEN` is also a secret Sites runtime
variable. Both the platform private access boundary and upload authorization remain active.

If access is revoked, refresh the supported Site service token through `get_site`, configure
the matching runtime upload secret, and use `pwsh -File scripts/store_kp_site_auth.ps1` to
replace the encrypted local credentials through hidden stdin. Never paste tokens into a
command line or document. Do not make the Site public to fix a credential problem.

Adding storage introduces the published storage base rate (approximately 25 hosting
credits/month plus traffic/file usage), covered by the plan's hosting allowance when
available. No database is provisioned. Current hosting promotional terms still apply.

To prepare another export, use a fresh destination, separate from all processing artifacts:

```powershell
$env:PYTHONPATH = "$PWD;$PWD\.venv\Lib\site-packages"
& "$env:APPDATA\uv\python\cpython-3.12-windows-x86_64-none\python.exe" -B -m scripts.export_kp_site `
  --directory tmp/direct-publication-preview/phase1-real-kp-20261125 `
  --output tmp/kp-next-static-export
```

For a manual data refresh, run `scripts/publish_kp_site.ps1 -OutputDirectory <preview>`
from the repository with the project Python dependencies on `PYTHONPATH`. For code changes,
use `scripts/build_kp_worker.py` with a prepared static export, then the Sites source helper
and private deployment flow. Reuse the existing Site identity and short-lived repository
credentials through helper stdin. Routine coverage refreshes do not redeploy code.

## Verification

Two exporter tests passed: generated reader-only artifacts, valid internal destinations,
no database/transcript/source JSON exports, sanitized search-index fields, and refusal to
overwrite an existing export or processing directory. JavaScript syntax, Ruff and diff
checks passed. Desktop browser inspection of the static export confirmed the budget search
finds October 19 and correction context retains its meeting date/URL without a Python server.

The Sites source helper pushed and packaged the exact source commit above. Native private
deployment returned `succeeded` and the Site URL. Browser navigation reached the expected
sign-in gate; authenticated hosted-page inspection was not performed. The local static
preview server was stopped after checks. The prior local-page full suite passed 362 tests;
the two additional exporter tests were run separately.
