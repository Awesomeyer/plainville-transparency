"""Export prepared KP reader pages for static hosting, without private processing artifacts."""

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader, select_autoescape

from api.automatic_summary import BASE, EASTERN, preview_location, render_snapshot
from api.kp_pages import BODY, OFFICIAL_LISTING, catalog


def export_site(directory, output):
    directory = preview_location(directory)
    output = Path(output).resolve()
    if output == directory or directory.is_relative_to(output) or output.is_relative_to(directory):
        raise ValueError("Export must be separate from processing artifacts")
    # A fresh destination prevents obsolete meeting pages surviving later exports.
    output.mkdir(parents=True, exist_ok=False)
    env = Environment(
        loader=FileSystemLoader(BASE / "templates"), autoescape=select_autoescape(("html", "xml"))
    )
    env.globals["url_for"] = lambda name, **kwargs: "/static/site.css"
    today = datetime.now(EASTERN).date().isoformat()
    items = [
        item for item in catalog(directory).values() if item["snapshot"] or item["day"] >= today
    ]
    upcoming = sorted(
        (item for item in items if item["day"] >= today), key=lambda item: (item["day"], item["id"])
    )
    recent = sorted(
        (item for item in items if item["day"] < today and item["snapshot"]),
        key=lambda item: (item["day"], item["id"]),
        reverse=True,
    )

    def save(path, text):
        target = output / path
        target.parent.mkdir(parents=True, exist_ok=True)
        text = text.replace("Private local preview", "Private hosted preview")
        text = text.replace("This private preview", "This private hosted preview")
        if path.endswith(".html"):
            page = BeautifulSoup(text, "html.parser")
            banner = page.select_one('[aria-label="Private preview"]')
            if banner:
                banner.string = "Private hosted preview · Public launch is still being prepared."
            text = str(page)
        target.write_text(text, encoding="utf-8")

    def page(template, **context):
        return env.get_template(template).render(
            body=BODY, official_listing=OFFICIAL_LISTING, **context
        )

    save("index.html", page("kp_home.html", upcoming=upcoming[:6], recent=recent[:12]))
    search = page("kp_search.html", q="", matches=[])
    save(
        "search/index.html",
        search.replace(
            "</main>",
            '<section id="static-results" class="kp-section" aria-live="polite"></section>'
            '<script src="/static/kp-hosted.js" defer></script></main>',
        ),
    )
    corrections = page("kp_corrections.html", meeting=None)
    save(
        "corrections/index.html",
        corrections.replace("</main>", '<script src="/static/kp-hosted.js" defer></script></main>'),
    )
    public_index = []
    for item in items:
        html = (
            render_snapshot(item["snapshot"])
            if item["snapshot"]
            else page("kp_pending_meeting.html", meeting=item)
        )
        save(f"meetings/{item['id']}/index.html", html)
        public_index.append(
            dict(
                id=item["id"],
                label=item["label"],
                day=item["day"],
                status=item["status"],
                url=item["url"],
                text=(item["snapshot"].summary_text if item["snapshot"] else ""),
            )
        )
    save("static/meetings.json", json.dumps(public_index, ensure_ascii=False))
    shutil.copyfile(BASE / "static/site.css", output / "static/site.css")
    shutil.copyfile(BASE / "static/kp-hosted.js", output / "static/kp-hosted.js")
    save("robots.txt", "User-agent: *\nDisallow: /\n")
    save("_headers", "/*\n  X-Robots-Tag: noindex, nofollow\n")
    return {"meetings": len(items), "destination": str(output)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(export_site(args.directory, args.output)))
