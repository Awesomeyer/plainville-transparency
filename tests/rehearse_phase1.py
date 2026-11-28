"""Rehearse Phase 1 with synthetic listings and a saved-response generator."""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

from bs4 import BeautifulSoup
from pypdf import PdfWriter

from api.automatic_summary import load_snapshot, render_snapshot
from pipeline.boarddocs_scraper import BoardDocsScraper
from pipeline.civicplus_scraper import CivicPlusScraper
from pipeline.db import get_db
from pipeline.local_document_run import run_document_pipeline
from pipeline.terra_runner import atomic_json, run_document_job_locked

BD = "Plainville School Committee"
KP = "King Philip School Committee"
BOARDDOCS_URL = "https://go.boarddocs.com/ma/plainville/Board.nsf/Public?open&id=fixture"
PACKET_URL = "https://www.kingphilip.org/files/fixture-agenda.pdf"
MINUTES_URL = "https://www.kingphilip.org/files/fixture-minutes.pdf"
SELECT_URL = "https://www.plainville.ma.us/AgendaCenter/ViewFile/Agenda/_1"
PLANNING_URL = "https://www.plainville.ma.us/AgendaCenter/ViewFile/Agenda/_2"


class FixtureAccount:
    used: ClassVar[list[int]] = [52, 36]

    def __init__(self, executable):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def observe(self):
        windows = {
            name: {"used_percent": used, "duration_minutes": duration, "resets_at": 1}
            for name, used, duration in zip(
                ("primary", "secondary"), self.used, (300, 10080), strict=True
            )
        }
        return {"available": True, "buckets": {"codex": windows}}


def write_pdf(url, path):
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.write(path)


def fixture_renderer(path, directory):
    directory.mkdir()
    page = directory / "page-1.jpg"
    page.write_bytes(b"fixture image placeholder")
    return [page]


def king_philip_listing(day, updated=False):
    title = day.strftime("%B %d, %Y")
    minutes = f'<a href="{MINUTES_URL}">{title} Minutes</a>' if updated else ""
    return f'<a href="{PACKET_URL}">{title} Meeting Agenda Packet</a>{minutes}'


def civicplus_listing(day):
    def row(meeting_date, url, title):
        return (
            f'<tr class="catAgendaRow"><td><h3><strong aria-label="Agenda for '
            f'{meeting_date:%B %d, %Y}"></strong></h3>'
            f'<p><a href="{url}">{title}</a></p></td></tr>'
        )

    return (
        f'<div id="cat1"><h2>Select Board</h2><a onclick="changeYear({day.year}, 1)">'
        f"{day.year}</a>{row(day, SELECT_URL, 'Select Board Meeting Agenda')}"
        f"{row(day + timedelta(days=1), SELECT_URL + '3', 'Board of Health Agenda')}</div>"
        f'<div id="cat2"><h2>Planning Board</h2><a onclick="changeYear({day.year}, 2)">'
        f"{day.year}</a>{row(day, PLANNING_URL, 'Planning Board Agenda')}</div>"
    )


def rehearse(output, source_db, *, renderer):
    today = date.today()
    instant = datetime(today.year, today.month, today.day, 16, tzinfo=UTC)
    day = today + timedelta(days=2)
    db = get_db(str(source_db))
    db.close()
    reports, calls = {}, []
    stage = "initial"

    def generate(run_dir, prompt, images, executable, timeout):
        calls.append({"stage": stage, "images": len(images)})
        if stage == "failed update":
            return 1
        if "BoardDocs fixture" in prompt:
            text = (
                "## School improvement plan\n\nThe committee is scheduled to discuss the "
                "school improvement plan. The agenda lists a proposed review in January. "
                f"[BoardDocs agenda, item 3]({BOARDDOCS_URL})\n\n"
                "## Transportation contract\n\nThe agenda lists a discussion of next year's "
                "bus service. It records the topic for discussion."
            )
        else:
            text = (
                "## Student transportation proposal\n\nThe committee is scheduled to discuss "
                "a synthetic $125,000 transportation proposal for fiscal year 2027. "
                f"[Agenda packet, PDF p. 1]({PACKET_URL}#page=1)\n\n"
                "## Budget discussion\n\nThe fixture agenda sets aside time to discuss the "
                "draft operating budget and the timeline for its next revision."
            )
            if stage == "recovery":
                text += (
                    "\n\n## Documented action\n\nThe synthetic minutes record a motion to "
                    "request a revised estimate. "
                    f"[Minutes, PDF p. 1]({MINUTES_URL}#page=1)"
                )
        (run_dir / "summary.md").write_text(text, encoding="utf-8")
        return 0

    run_model = partial(
        run_document_job_locked,
        executable="fixture",
        renderer=renderer,
        generator=generate,
        account_factory=FixtureAccount,
        generation_mode="saved-response-replay",
    )
    boarddocs_list = [
        {"numberdate": day.strftime("%Y%m%d"), "name": "BoardDocs fixture", "unique": "fixture"}
    ]
    boarddocs_html = (
        "<h2>3. School improvement plan</h2><p>Review in January.</p>"
        '<h2>4. Transportation contract</h2><div class="print-file">'
        '<a href="/fixture.pdf">Transportation exhibit.pdf</a></div>'
    )
    with (
        patch.object(BoardDocsScraper, "_get_meeting_list", return_value=boarddocs_list),
        patch.object(BoardDocsScraper, "_get_agenda_html", return_value=boarddocs_html),
        patch("pipeline.boarddocs_scraper.time.sleep"),
        patch("pipeline.kingphilip_scraper._fetch") as kp_listing,
        patch.object(CivicPlusScraper, "fetch_index_page", return_value=""),
    ):
        kp_listing.return_value = king_philip_listing(day)
        for stage, offset in [
            ("initial", 0),
            ("duplicate", 0),
            ("failed update", 0),
            ("same-day retry", 0),
            ("recovery", 1),
        ]:
            if stage == "failed update":
                kp_listing.return_value = king_philip_listing(day, updated=True)
            reports[stage] = run_document_pipeline(
                source_db,
                output,
                fetch=write_pdf,
                run_model=run_model,
                now=instant + timedelta(days=offset),
            )
            if stage == "initial":
                meeting_id = next(
                    job["meeting_id"] for job in reports[stage]["jobs"] if job["body"] == KP
                )
                prior = load_snapshot(output, meeting_id)
            if stage in {"failed update", "same-day retry"}:
                assert load_snapshot(output, meeting_id) == prior
    recovered = load_snapshot(output, meeting_id)
    page = BeautifulSoup(render_snapshot(recovered), "html.parser")
    assert page.select_one(f'a[href="{MINUTES_URL}#page=1"]')
    assert page.select_one(f'.meeting-agenda-links a[href="{PACKET_URL}"]')
    assert len(recovered.completed_document_ids) == 2
    evidence = {
        "reports": reports,
        "fixture_generator_calls": calls,
        "mode": "synthetic saved-response rehearsal",
    }
    atomic_json(output / "rehearsal.json", evidence)
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fixture_db = args.output.with_suffix(".fixture.db")
    if args.output.exists() or fixture_db.exists():
        parser.exit(2, "Choose a fresh demo directory and fixture database.\n")
    from pipeline.terra_runner import render_pdf

    rehearse(args.output, fixture_db, renderer=render_pdf)
    print(args.output.resolve() / "rehearsal.json")
