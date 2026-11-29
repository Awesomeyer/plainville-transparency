"""Read-only King Philip page data from prepared snapshots and local meeting metadata."""

import re
import sqlite3
from contextlib import closing
from datetime import date, datetime

from api.automatic_summary import EASTERN, snapshot_index
from api.rendering import safe_source_url

BODY = "King Philip School Committee"
OFFICIAL_LISTING = "https://www.kingphilip.org/about/school-committee/"


def date_label(day):
    value = date.fromisoformat(day)
    return f"{value:%B} {value.day}, {value.year}"


def catalog(directory):
    entries = {}
    database = directory / "pilot.db"
    if database.exists():
        if database.is_symlink() or database.stat().st_nlink != 1:
            raise ValueError("Linked meeting metadata refused")
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            rows = db.execute(
                "SELECT m.id, m.meeting_date, d.title, d.source_url FROM meetings m "
                "JOIN documents d ON d.meeting_id=m.id AND d.body_slug=m.body_slug "
                "WHERE m.body_slug=? ORDER BY d.id",
                (BODY,),
            ).fetchall()
        for row in rows:
            if re.search(
                r"\bsub[\s-]*committee\b|\bsick[\s-]*bank\b",
                f"{row['title']} {row['source_url']}",
                re.I,
            ):
                continue
            if not safe_source_url(row["source_url"]):
                continue
            item = entries.setdefault(
                row["id"],
                dict(
                    id=row["id"],
                    day=row["meeting_date"],
                    label=date_label(row["meeting_date"]),
                    url=f"/meetings/{row['id']}",
                    sources=[],
                    snapshot=None,
                    status="Summary pending",
                    updated=None,
                ),
            )
            item["sources"].append(dict(title=row["title"], url=row["source_url"]))
    for snapshot in snapshot_index(directory):
        if snapshot.body != BODY:
            continue
        item = entries.setdefault(
            snapshot.meeting_id,
            dict(
                id=snapshot.meeting_id,
                day=snapshot.meeting_date,
                label=date_label(snapshot.meeting_date),
                url=f"/meetings/{snapshot.meeting_id}",
                sources=[],
            ),
        )
        item.update(
            snapshot=snapshot,
            status="Recording coverage"
            if snapshot.recording_source or snapshot.source_kind == "recording"
            else "Document coverage",
            updated=datetime.fromisoformat(snapshot.published_at)
            .astimezone(EASTERN)
            .strftime("%b %d, %Y · %H:%M %Z"),
        )
    return entries
