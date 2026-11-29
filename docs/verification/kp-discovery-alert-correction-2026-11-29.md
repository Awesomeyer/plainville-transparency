# King Philip discovery-alert correction — November 29, 2026

## Observed run

The November 29 daily report completed discovery: 215 documents found/inserted and 10 recordings found. It recorded six holds (two dates for each of three source links), no processing jobs, no processing failures, no deferred work and no pending alerts after delivery. The existing meeting page was preserved. This verifies discovery/reporting/notification execution, not fresh unattended generation or transcription.

A read-only Task Scheduler query found `King Philip Meeting Pages` Ready, last result 0, last invocation November 29 at 11:05:48 Eastern, next run November 30 at 08:00 Eastern. The persisted due-day report began at 10:59:25 Eastern. These observations do not establish that the ordinary 08:00 trigger ran; catch-up/logon and duplicate invocations are possible.

## Causes and correction

- The Sick Bank Unit A document was treated as a full-committee source and created conflicts against the selected October 19 pilot. The pilot scraper now excludes explicit sick-bank and subcommittee sources before deriving date conflicts. Legacy private scraper behavior is unchanged.
- The malformed filename `September-23-22024-Agenda-Exhibits.pdf` was partially matched as year 2202. Date patterns now require the four-digit year to end before any following digit; an invalid filename date no longer overrides a valid listing date.
- The PDF named `April-25-2025-Minutes-Approved-1.pdf` actually identifies August 25, 2025 on its first page. Its filename disagreement is real. Pre-existing archive disagreements outside the coverage date/pilot selection now establish a separate conflict baseline rather than generating current-work holds. Current dates and selected pilots still alert; newly discovered conflicts involving older dates still alert after baseline establishment. Failed/empty listings do not establish the baseline.

Official PDF inspected: https://www.kingphilip.org/wp-content/uploads/2025/12/April-25-2025-Minutes-Approved-1.pdf . The live HTML probe returned none of the three target anchors, so this report does not claim current link labels were independently verified. The delivered email and saved run state provide the observed conflict details.

## Validation and boundaries

43 focused parser/daily tests passed in 11.270 seconds. Regression tests cover five-digit malformed years, sick-bank exclusion before conflict handling, initial archive suppression, newly discovered older conflicts, and retained alerts for selected pilot dates. A pre-existing clock-dependent media-cleanup test initially failed because generated timestamps used wall time against a fixed fixture clock; the fixture now supplies deterministic writer timestamps.

The full suite passed 357 tests in 42.505 seconds outside the sandbox. Ruff and diff checks passed. Tests use disposable local databases and fixture services. No real pipeline rerun, email send, live database/state edits, or page regeneration was performed. Existing delivered notices remain in saved history. The next normal discovery applies the corrected parser and establishes the conflict baseline; today's completed day is not reset. Changes are uncommitted.
