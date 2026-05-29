# Product Loop Dry-Run Verification - 2026-05-21

Scope: verify the remaining v3.5 product loop without changing scraper, summarizer, digest,
alert, scheduler, deployment, or public-site behavior.

## Commands

```powershell
uv run python -m pipeline.digest --digest-only --dry-run --preview-html tmp\digest-product-loop-preview.html
uv run python -m pipeline.digest --alert-only --dry-run
uv run python -m pipeline.summarize --dry-run --limit 5
uv run python -m pipeline.summarize --dry-run --all --limit 10
uv run python -m unittest discover -s tests
uv run ruff check pipeline tests
uv run uvicorn api.main:app --host 127.0.0.1 --port 8765
```

Local site routes were also checked with HTTP requests and the in-app browser:

```text
http://127.0.0.1:8765/
http://127.0.0.1:8765/bodies/King%20Philip%20School%20Committee
http://127.0.0.1:8765/search?q=budget
```

## Results

- Weekly digest dry-run succeeded.
  - Subject: `Plainville Transparency Digest - May 15-May 21, 2026`
  - Content count: `26` summaries, `0` videos.
  - Preview written to `tmp\digest-product-loop-preview.html`.
- KP alert dry-run succeeded.
  - Result: no unalerted KP Policy Subcommittee meetings in the next 7 days.
- Normal summarizer dry-run succeeded.
  - Result: `0` current candidate documents.
- `--all` summarizer dry-run succeeded.
  - Result: `10` would summarize, all non-priority leftovers.
- Gemini configuration presence was checked without printing secrets.
  - `GEMINI_API_KEY` is set.
  - No live Gemini generation was performed in this pass because there were no current
    priority candidates and this pass avoided DB-changing summarization.
- Tests passed.
  - `uv run python -m unittest discover -s tests`
  - Result: 63 tests passed.
- Ruff passed.
  - `uv run ruff check pipeline tests`
  - Result: all checks passed.
- Local FastAPI site rendered successfully.
  - `/`: HTTP 200; browser title `Plainville Transparency - Home`; body links present.
  - `/bodies/King%20Philip%20School%20Committee`: HTTP 200; KP body content present.
  - `/search?q=budget`: HTTP 200; search results page rendered with budget results.
  - Temporary server was stopped after verification.

## Conclusion

The non-destructive v3.5 product-loop checks passed: digest preview, KP alert dry-run,
summarizer dry-run, tests, lint, and local site rendering are healthy. The only remaining
gap is a live Gemini summarization smoke test, which should either wait for a new priority
candidate or be run deliberately against one non-priority leftover if changing the DB is
acceptable.
