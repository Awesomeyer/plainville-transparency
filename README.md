# plainville-transparency-v3

Civic transparency tool for Plainville, MA. Scrapes meeting documents from town and school
governing bodies, generates plain-English AI summaries via Gemini, and delivers them as a
weekly email digest. Alerts immediately when the KP Policy Subcommittee posts a new agenda.

Replaces [plainville-transparency-v2](https://github.com/Awesomeyer/plainville-transparency-v2),
which grew an admin pipeline and staging queue that wasn't serving the core need.

---

## What this does

- **Scrapes** agendas, minutes, and packets from CivicPlus, BoardDocs, and kingphilip.org
- **Summarizes** each document with Gemini 2.5 Flash (free tier)
- **Emails** a weekly digest of new summaries via Gmail SMTP
- **Alerts** immediately when a new KP Policy Subcommittee meeting is posted (2-day notice window)
- **Hosts** a minimal read-only website for browsing and searching summaries

---

## Architecture

```
pipeline/
  civicplus_scraper.py    ~20 Plainville municipal bodies (CivicPlus AgendaCenter)
  boarddocs_scraper.py    Plainville School Committee (BoardDocs API)
  kingphilip_scraper.py   King Philip Regional School Committee (WordPress)
  summarize.py            Gemini summarization; summaries auto-approved
  digest.py               Weekly digest email + KP Policy Subcommittee alert

api/
  main.py                 FastAPI app (read-only public routes only)
  routes/public.py        /, /bodies/{slug}, /meetings/{id}, /search

Scheduler (APScheduler):
  Daily   → kingphilip_scraper → alert if new Policy Subcommittee meeting
  Weekly  → all scrapers → summarize → digest email
```

---

## What was learned from v2

- **The staging/promotion pipeline wasn't needed.** Summaries auto-approve and Gemini output
  has been reliable enough not to need a manual gate.
- **King Philip packets should be sent as raw PDF.** Mixed encoding in combined packets
  confuses pypdf; Gemini reads the visual layout directly.
- **BoardDocs minutes appear on the next meeting's agenda**, not as top-level entries.
  `_parse_minutes_date()` handles four filename date patterns.
- **KP Policy Subcommittee posts with only 2-day notice** — a weekly scrape will miss meetings.
  It needs a daily scrape and an immediate alert.
- **Pydantic Settings needs `extra = "ignore"`** to avoid errors when .env has undeclared keys.
- **Clear `__pycache__` before starting the dev server** to avoid stale .pyc blocking hot reload.

---

## Setup

*(to be documented once scaffold is implemented)*

---

## Environment variables

See `.env.example` for all required variables.

---

## Stack

| Layer | Technology |
|-------|-----------|
| Web framework | FastAPI + Uvicorn |
| Database | SQLite |
| AI summaries | Gemini 2.5 Flash via `google-genai` |
| Scraping | `requests` + `beautifulsoup4` |
| PDF extraction | `pypdf` |
| Email | Gmail SMTP (`smtplib`) |
| Scheduler | APScheduler |
| Deployment | Railway or Fly.io (free tier) |
