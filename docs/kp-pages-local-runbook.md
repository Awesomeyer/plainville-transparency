# King Philip resident pages — local preview

The opt-in automatic preview now presents a KP homepage, existing generated meeting pages,
pending-summary pages with official sources, a styled search page and a correction page.
It uses the existing visual style and stable `/meetings/{id}` URLs.

## Preview

From the repository root in PowerShell:

```powershell
$env:PYTHONPATH = "$PWD;$PWD\.venv\Lib\site-packages"
& "$env:APPDATA\uv\python\cpython-3.12-windows-x86_64-none\python.exe" -B -m api.local_automatic_preview `
  --directory tmp/direct-publication-preview/phase1-real-kp-20261125 --port 8775
```

Open `http://127.0.0.1:8775/`. Stop with Ctrl+C. This serves on loopback only and retains
private/noindex response headers. It reads the preview's existing `pilot.db` through a
read-only SQLite connection and its prepared snapshots. It does not scrape, generate,
send mail, or write data on HTTP requests.

## Behavior

- Upcoming dates, including today in Eastern time, appear nearest first (up to six).
  Explicit subcommittee/sick-bank entries and other boards are excluded.
- Recent generated coverage appears newest meeting first (up to twelve), with document
  or recording coverage status and Eastern update times. Older prepared entries remain
  available through search and their meeting URLs.
- Meetings with saved official documents but no generated summary have a pending page.
  Later generation fills that same URL through the existing snapshot path.
- The current approved dataset has no upcoming full-committee entries, so it displays an
  honest empty state and an official committee link. Tests cover populated upcoming lists.
- Correction links on meeting pages carry the meeting ID. The correction page shows the
  meeting date, return link and full meeting URL, explains what to include and how reports
  are handled. The contact address is deliberately unconfigured and no reports are collected.

## Verification — November 29, 2026

24 focused page/preview tests passed. The full suite passed 362 tests in 32.412 seconds
outside the sandbox; results were observed directly, not reconstructed as collector output.
Ruff and diff checks passed. New tests cover ordering and scope, pending source pages,
existing-page/navigation links, correction context, empty states, safe query escaping,
read-only behavior and private headers. Desktop browser inspection used the approved
October 19 snapshot and checked the homepage, meeting navigation and correction page.
The browser tool could not click the offscreen correction link; navigating to its observed
URL succeeded, and route/link tests independently verify that destination.

This is local implementation/self-review evidence. An independent review is appropriate
before a release boundary. No public hosting/deployment, new email address, real source or
model calls, pipeline rerun, database mutation, or scheduler change was performed. The
temporary desktop preview server was stopped after inspection. Phone-readability QA and
runner logging remain explicitly deferred. Changes are uncommitted.
