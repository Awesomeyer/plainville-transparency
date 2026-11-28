"""Controlled source import command for v3.5.

This imports recent source documents only. It deliberately does not summarize,
alert, digest, or send email.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import logging
import os
from collections.abc import Iterable

from pipeline import boarddocs_scraper, kingphilip_scraper
from pipeline.civicplus_scraper import CivicPlusScraper
from pipeline.db import get_db
from pipeline.source_checks import SourceCheckResult, make_run_id

logger = logging.getLogger(__name__)

IMPORTABLE_BODIES = (
    "King Philip School Committee",
    "Plainville School Committee",
    "Select Board",
    "Planning Board",
)


def _run_civicplus_import(
    *,
    db_path: str,
    run_id: str,
    body_slug: str,
    recent_only: bool,
    pilot: bool = False,
) -> list[SourceCheckResult]:
    db = get_db(db_path)
    try:
        scraper = CivicPlusScraper(
            db=db,
            body_filter=body_slug,
            recent_only=recent_only,
            **({"pilot": True} if pilot else {}),
        )
        scraper.run()
        return [
            result
            for result in scraper.record_source_checks(run_id=run_id)
            if result.body_slug == body_slug
        ]
    finally:
        db.close()


def run_source_import(
    *,
    db_path: str,
    bodies: Iterable[str] = IMPORTABLE_BODIES,
    recent_only: bool = True,
    pilot: bool = False,
    pilot_dates: tuple[str, ...] = (),
) -> list[SourceCheckResult]:
    requested = set(bodies)
    run_id = make_run_id()
    results: list[SourceCheckResult] = []

    if "Plainville School Committee" in requested:
        with contextlib.redirect_stdout(io.StringIO()):
            result = boarddocs_scraper.run(
                db_path=db_path,
                recent_only=recent_only,
                run_id=run_id,
                **({"pilot": True, "pilot_dates": pilot_dates} if pilot else {}),
            )
        results.append(result)
    if "King Philip School Committee" in requested:
        with contextlib.redirect_stdout(io.StringIO()):
            result = kingphilip_scraper.run(
                db_path=db_path,
                recent_only=recent_only,
                run_id=run_id,
                **({"pilot": True} if pilot else {}),
            )
        results.append(result)
    for body_slug in ("Select Board", "Planning Board"):
        if body_slug in requested:
            results.extend(
                _run_civicplus_import(
                    db_path=db_path,
                    run_id=run_id,
                    body_slug=body_slug,
                    recent_only=recent_only,
                    **({"pilot": True} if pilot else {}),
                )
            )

    return results


def print_results(results: list[SourceCheckResult]) -> None:
    print("Plainville Source Import")
    print("========================")
    for result in results:
        print(f"* {result.body_slug}")
        print(f"  status:    {result.status}")
        print(f"  mode:      {result.check_mode}")
        print(f"  meetings:  {result.meetings_found}")
        print(f"  found:     {result.documents_found}")
        print(f"  inserted:  {result.documents_inserted}")
        print(f"  skipped:   {result.documents_skipped}")
        print(f"  latest:    {result.latest_document_date or 'none'}")
        if result.errors:
            print(f"  errors:    {len(result.errors)}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Import recent source documents only. This does not summarize, alert, "
            "digest, or send email."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--db-path",
        default=os.environ.get("DB_PATH", "plainville.db"),
        help="SQLite database file path",
    )
    parser.add_argument(
        "--body",
        action="append",
        choices=IMPORTABLE_BODIES,
        help="Limit import to one body; may be repeated.",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Import full source history where supported instead of only recent items.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)-8s %(name)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    results = run_source_import(
        db_path=args.db_path,
        bodies=args.body or IMPORTABLE_BODIES,
        recent_only=not args.full,
    )
    print_results(results)


if __name__ == "__main__":
    main()
