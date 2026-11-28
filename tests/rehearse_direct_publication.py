"""Prepare a private direct-publication page by replaying the saved October 19 KP pilot."""

from __future__ import annotations

import argparse
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from api.automatic_summary import preview_location
from pipeline.direct_publication_preview import export_page, publish


class SavedPilotText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_article = False
        self.capture = None
        self.parts = []
        self.text = []
        self.link = None

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.in_article = True
        if self.in_article and tag in {"h3", "p"}:
            self.capture = tag
            self.text = []
        if self.capture and tag == "a":
            self.link = dict(attrs).get("href")
            if self.link and self.link.startswith("official-agenda-and-exhibits.pdf"):
                self.link = self.link.replace(
                    "official-agenda-and-exhibits.pdf",
                    "https://www.kingphilip.org/wp-content/uploads/2026/10/"
                    "School-Committee-Meeting-101926.pdf",
                    1,
                )
            if self.link:
                self.text.append("[")

    def handle_data(self, data):
        if self.capture:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.capture and self.link:
            self.text.append(f"]({self.link})")
            self.link = None
        if tag == self.capture:
            prefix = "### " if tag == "h3" else ""
            self.parts.append(prefix + " ".join("".join(self.text).split()))
            self.capture = None
        if tag == "article":
            self.in_article = False


def rehearse(output):
    output = preview_location(output)
    if output.exists():
        raise ValueError("use a fresh preview directory")
    pilot = Path(__file__).resolve().parents[1] / "tmp/kp-public-pilot-2026-10-19"
    parser = SavedPilotText()
    parser.feed((pilot / "meeting.html").read_text(encoding="utf-8"))
    saved_response = format_video_labels("\n\n".join(parser.parts))
    if not saved_response.strip():
        raise ValueError("saved pilot has no summary text to replay")
    output.mkdir(parents=True)
    response_file = output / "saved-response.md"
    response_file.write_text(saved_response, encoding="utf-8")
    snapshot = publish(
        output,
        meeting_id=177,
        body="King Philip School Committee",
        meeting_date="2026-10-19",
        source_kind="packet",
        source_title="October 19 agenda and exhibits",
        source_url="https://www.kingphilip.org/wp-content/uploads/2026/10/"
        "School-Committee-Meeting-101926.pdf",
        source_note="Saved pilot excerpt covering the budget and MCAS presentations only. "
        "Other business is not included. Source links and seek times are below.",
        source_path=pilot / "official-agenda-and-exhibits.pdf",
        saved_response_path=response_file,
    )
    page = export_page(snapshot, output)
    report = {
        "page": str(page),
        "url": "/meetings/177",
        "mode": snapshot.generation_mode,
        "published_locally": True,
        "live_publication": False,
        "new_ai_call": False,
        "factual_verification": False,
        "approval": False,
        "claim_filtering": False,
        "summary_matches_saved_response": snapshot.summary_text == saved_response,
    }
    (output / "proof.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def format_video_labels(text):
    """Keep source links first and video timestamps second, preserving destinations."""
    text = re.sub(r"\[[^\]\n]*TelVue at (\d{1,2}:\d{2}:\d{2})\]", r"[Video timestamp: \1]", text)
    link = r"\[[^\]\n]+\]\([^\n]+?\)"
    video = r"\[Video timestamp: [^\]\n]+\]\([^\n]+?\)"
    return re.sub(rf"({video}) · ({link})", r"\2 · \1", text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    print(json.dumps(rehearse(parser.parse_args().output)))
