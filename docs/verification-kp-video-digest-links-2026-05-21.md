# KP Video Digest Links Verification - 2026-05-21

Scope: add KP meeting video discovery and include newly discovered videos in the weekly email digest. This did not change scraper document behavior, summarization behavior, KP Policy alert rules, deployment, or the public site.

## Changes Verified

- Added `meeting_videos` storage for discovered meeting videos.
- Added `pipeline.kp_videos` to discover KP School Committee videos from the Wrentham Cable 8 Dacast playlist.
- Wired scheduler runs to discover KP videos before alert/digest delivery.
- Updated weekly digest rendering to include a `New Meeting Videos` section when non-baseline, unsent videos are first seen in the past 7 days.
- First real discovery run seeds existing Dacast playlist items as baseline, so the next digest does not include the full historical archive.

## Real DB Baseline

After running `uv run python -m pipeline.kp_videos`:

- `meeting_videos` rows: 21
- baseline rows: 21
- non-baseline unsent rows: 0
- newest baseline item: `KP School Committee - March 23, 2026`

## Verification Commands

- `uv run python -m unittest tests.test_db tests.test_digest tests.test_kp_videos`
  - Result: passed, 20 tests
- `uv run ruff check pipeline tests`
  - Result: passed
- `uv run python -m unittest discover tests`
  - Result: passed, 63 tests
- `uv run python -m pipeline.digest --digest-only --dry-run --preview-html tmp\digest-preview.html`
  - Result: digest preview rendered
  - Reported: 26 summaries, 0 videos

## Expected Behavior Going Forward

Daily scheduled runs will refresh the KP Dacast playlist. Videos that appear after the baseline will be stored as non-baseline items. The weekly digest will include links for non-baseline videos first seen in the past 7 days, then mark those video rows as sent after a real email send succeeds.
