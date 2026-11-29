# Daily local output → private Site — November 29, 2026

## Completed

The saved local reader pages can now update the existing owner-private Site using the
existing Windows task. The integration was tested through a fresh Task Scheduler invocation,
not only the authoring shell. It creates no second processing task or model job.

The Site moved from static hosting to a small Worker with one R2 object containing the
reader bundle. Its initial fallback is the prior checked pages. Source commit
`466c3e7e4761b94f48f83a89edf57cbeac4cd327` was pushed/packaged through the Sites helper.
Deployment `appgdep_6b0c7c1ea4ec8191982cc8acac9e5866` succeeded privately, using environment
revision 1. D1 remains unused; the only storage binding is `BUCKET`.

## Live evidence

- Manual upload through Windows PowerShell 5 and encrypted current-user credentials
  succeeded: 57,446 reader bytes, hash
  `558c89ff90206552f9168c7965220d0245943a1c82a336daa65c4e519395a94a`.
  Independent HTTP readback from the hosted status endpoint matched the upload hash.
- The deployed writer rejected a request missing its additional upload secret with 401,
  and an invalid bundle with 400. Hosted hash was unchanged after both rejected requests.
  An authenticated GET of the hosted homepage returned 200 with the recent-coverage section.
- After enabling the local `hosted-site.json` marker, the existing task was started only
  after verifying the due day was already complete and no task was running. It skipped
  processing, reused saved output and returned 0. Its publish report was freshly written,
  with `unchanged=true` and the same verified hash. No discovery/transcription/model call
  was needed for this task check.
- Task state returned Ready; observed last invocation November 29 at 14:26:53 Eastern,
  next scheduled run November 30 at 08:00 Eastern. No task registration or trigger change
  was required: the task already points at `scripts/run_kp_daily.ps1`.

## Software checks

- 367 full-suite Python tests passed in 26.661 seconds outside the sandbox before adding
  the dedicated runner regression. Final focused uploader/runner/exporter run passed six
  tests in 2.340 seconds.
- The real PowerShell runner was tested with synthetic process results: a processing
  failure skips publishing; an upload failure is not masked; both-success returns 0.
  The initial temporary credential fixture failed in the sandbox and then hit a Windows
  PowerShell module-autoload issue. Its unnecessary command dependency was replaced with
  a synthetic .NET SecureString fixture; the corrected test passed without real credentials.
- Node worker checks passed for authorization, replacement/idempotence, invalid-file and
  incomplete-bundle rejection, failed storage-write preservation, readback and route safety.
- Live `--verify-only` checks exercised the actual deployed writer after the change.
- Ruff, formatting and diff checks passed. Secrets were not collected as command evidence.

## Boundaries and recovery

The updater acquires the same process-held writer lock as generation, uploads only reader
content to the fixed HTTPS Site origin, refuses redirects, limits bundles to 2 MiB and
requires matching readback before recording success. Missing/invalid/oversized output
does not replace the hosted bundle. A network interruption after storage acceptance can
leave the new bundle live while the task reports failure; retry is safe and idempotent.

The existing processing retry policy is unchanged. Upload failure is visible through a
nonzero task result and latest publish-status file; it retries from local output on the
next successful daily invocation. This does not add per-run logging infrastructure.

Private Site service access and the upload credential are encrypted for the signed-in
Windows user under their local profile, independently of this chat and repository Git
credentials. If revoked, refresh access using the supported Sites tools and hidden-input
setup script. Code/deployment details and disable instructions are in
`docs/chatgpt-sites-hosting.md`.

The next ordinary scheduled run with newly discovered materials is still to be observed.
Public audience, correction email address, narrow-screen QA and runner logging remain
deferred. An independent review remains appropriate at a public-release boundary. The
parent repository changes remain uncommitted; the separate Site source is already deployed.
