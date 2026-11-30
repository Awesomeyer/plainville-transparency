# King Philip input recovery — November 30, 2026

## Implemented and verified

The bounded PDF downloader now sends the existing scraper User-Agent to
www.kingphilip.org, including after redirects to that host. Other approved hosts
retain the default requests identity. Existing host, size, timeout, redirect and
PDF-signature checks still apply.

The actual download_pdf function retrieved both previously blocked PDFs into
temporary storage. The approved September 23, 2024 minutes were 886,919 bytes.
The agenda/exhibits were 5,228,809 bytes. Retry counters and completed-day state
were preserved for the next ordinary run.

Changed notice messages now become pending even when a previous message with the
same key was delivered. Identical messages retain their delivery status.

The downloader and daily-workflow suites passed 38 tests. Regression tests cover
the KP host header boundary and changed-hold delivery followed by duplicate
suppression. Scoped Ruff passed after correcting one test line-length issue.

## October 19 packet follow-up

The original packet hash observed in this session was
`f0bfcf97237bd01c51ea62e1cc04290bb401fd50e87298d80ddcc8bad8f1cfee`.
The pub-2 packet hash was
`289a343e0de87a48da7a4d7400923258c648d0b447bf53c947b660613f6e5161`.
Both were 15,854,854 bytes and 42 pages. All page content streams, decoded image
streams, boxes and rotations matched. PDF creation/modification metadata differed.
The original hash matches the saved snapshot. Empty extracted text was not used
as proof of equivalent content.

The district lists the original URL as both approved minutes and agenda/exhibits.
That labeling remains unresolved. The daily workflow now verifies both exact
hashes in temporary storage before omitting the pub-2 alias from processing.
The saved approved snapshot and source database rows are retained. A changed
hash, failed download or third packet preserves the ordinary ambiguity hold.
Each due run rechecks the versions. The report records successful alias omission
as a warning so this meeting-specific decision remains visible.

The exception was verified against the real saved rows and live files. It selected
document 1 from input IDs 1 and 217 without changing the database or daily state.
The regression exercises the normal daily entry point, retained original source,
repeat-run generation suppression, changed-file hold and third-packet hold.
The focused downloader/daily suites passed 39 tests. The full suite passed all
371 tests in 53.196 seconds outside the sandbox. The initial sandbox invocation
stalled at local HTTP tests and was interrupted. Scoped Ruff and diff whitespace
checks passed. November 30 processing/publish reports are retained alongside this
record under `kp-november30-baseline/` for comparison with December 1.

## December 1 scheduled-run check

November 30 at 09:36 Eastern, both Windows tasks were Ready. Structured Scheduler
readback confirms the KP action uses this checkout's `scripts/run_kp_daily.ps1`,
the approved source database and preview directory, and `-SendAlerts`.
The private digest action uses the repaired runner under
`Dev/archive/system-security-check`, with that directory as its working directory.
The digest last ran November 30 at 07:00:01 with result 1 and is next due
December 1 at 07:00 Eastern. Its verification remains separate from KP at 08:00.

November 30 Task Scheduler readback showed last run 08:00:01 Eastern, result 0,
and next run December 1 at 08:00. No matching Operational events were available
to identify the trigger. After the December 1 run, retain the overwritten JSON
reports and inspect both retries, holds, actual jobs, allowance deferrals,
attention status and hosted readback. Fresh unattended generation/transcription
requires direct evidence when eligible material reaches those stages.

## Private digest recovery check

Both https://plainville.northtv.net/ and https://northtv.net/ returned the official
maintenance page today. It offers the North TV YouTube channel and four live
streams, with no replacement board archive navigation. A source URL change is
not justified by this response. The prior logs establish November 29 SMTP
submission and November 30 empty-digest skipping, with North TV discovery still
causing the overall exit code 1. Mailbox receipt remains unverified.

Public release, other-board expansion and the existing deferred work retain
their documented status.
