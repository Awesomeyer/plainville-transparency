"""Evidence-only source verification command for v3.5."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import logging
import os
from collections.abc import Iterable
from dataclasses import asdict

from pipeline import boarddocs_scraper, kingphilip_scraper
from pipeline.civicplus_scraper import CivicPlusScraper
from pipeline.db import get_db
from pipeline.source_checks import (
    SourceCheckResult,
    make_run_id,
    record_source_check_result,
    source_key,
)

logger = logging.getLogger(__name__)

PRIORITY_BODIES = (
    "King Philip School Committee",
    "Plainville School Committee",
    "Select Board",
    "Planning Board",
)

_CIVICPLUS_BODIES = ("Select Board", "Planning Board")


def _failed_result(
    *,
    run_id: str,
    scraper_name: str,
    body_slug: str,
    exc: Exception,
) -> SourceCheckResult:
    return SourceCheckResult(
        run_id=run_id,
        source_key=source_key(scraper_name, body_slug),
        scraper_name=scraper_name,
        body_slug=body_slug,
        check_mode="dry_run",
        errors=[str(exc)],
    ).finish("failed")


def _record(db_path: str, result: SourceCheckResult) -> None:
    db = get_db(db_path)
    try:
        record_source_check_result(db, result)
    finally:
        db.close()


def _run_boarddocs(db_path: str, run_id: str, *, recent_only: bool) -> SourceCheckResult:
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            result = boarddocs_scraper.run(
                db_path=db_path,
                dry_run=True,
                recent_only=recent_only,
                run_id=run_id,
            )
    except Exception as exc:
        logger.exception("Plainville School Committee source check failed")
        result = _failed_result(
            run_id=run_id,
            scraper_name=boarddocs_scraper.SCRAPER_NAME,
            body_slug=boarddocs_scraper.BODY_SLUG,
            exc=exc,
        )
    _record(db_path, result)
    return result


def _run_kingphilip(db_path: str, run_id: str, *, recent_only: bool) -> SourceCheckResult:
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            result = kingphilip_scraper.run(
                db_path=db_path,
                dry_run=True,
                recent_only=recent_only,
                run_id=run_id,
            )
    except Exception as exc:
        logger.exception("King Philip School Committee source check failed")
        result = _failed_result(
            run_id=run_id,
            scraper_name=kingphilip_scraper.SCRAPER_NAME,
            body_slug=kingphilip_scraper.BODY_SLUG,
            exc=exc,
        )
    _record(db_path, result)
    return result


def _run_civicplus_body(
    db_path: str,
    run_id: str,
    body_slug: str,
    *,
    recent_only: bool,
) -> list[SourceCheckResult]:
    db = get_db(db_path)
    try:
        scraper = CivicPlusScraper(
            db=db,
            dry_run=True,
            body_filter=body_slug,
            recent_only=recent_only,
        )
        with contextlib.redirect_stdout(io.StringIO()):
            scraper.run()
        results = [
            result
            for result in scraper.source_check_results(run_id=run_id)
            if result.body_slug == body_slug
        ]
        if not any(result.body_slug == body_slug for result in results):
            result = SourceCheckResult(
                run_id=run_id,
                source_key=source_key("civicplus_plainville", body_slug),
                scraper_name="civicplus_plainville",
                body_slug=body_slug,
                check_mode="dry_run",
                errors=scraper.stats.errors.copy(),
            ).finish()
            results.append(result)
    except Exception as exc:
        logger.exception("%s source check failed", body_slug)
        results = [
            _failed_result(
                run_id=run_id,
                scraper_name="civicplus_plainville",
                body_slug=body_slug,
                exc=exc,
            )
        ]

    for result in results:
        if result.check_mode == "dry_run":
            result.documents_inserted = 0
        record_source_check_result(db, result)
    db.close()
    return results


def run_source_checks(
    *,
    db_path: str,
    bodies: Iterable[str] = PRIORITY_BODIES,
    recent_only: bool = True,
) -> list[SourceCheckResult]:
    requested = set(bodies)
    run_id = make_run_id()
    results: list[SourceCheckResult] = []

    if "Plainville School Committee" in requested:
        results.append(_run_boarddocs(db_path, run_id, recent_only=recent_only))
    if "King Philip School Committee" in requested:
        results.append(_run_kingphilip(db_path, run_id, recent_only=recent_only))

    for body_slug in _CIVICPLUS_BODIES:
        if body_slug in requested:
            results.extend(_run_civicplus_body(db_path, run_id, body_slug, recent_only=recent_only))

    return results


def print_results(results: list[SourceCheckResult]) -> None:
    print("Plainville Source Check")
    print("=======================")
    for result in results:
        print(f"* {result.body_slug}")
        print(f"  status:    {result.status}")
        print(f"  mode:      {result.check_mode}")
        print(f"  meetings:  {result.meetings_found}")
        print(f"  documents: {result.documents_found}")
        print(f"  latest:    {result.latest_document_date or 'none'}")
        if result.errors:
            print(f"  errors:    {len(result.errors)}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Run evidence-only source verification. This writes source_check_runs rows "
            "but does not insert documents, summarize, alert, or send email."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--db-path",
        default=os.environ.get("DB_PATH", "plainville.db"),
        help="SQLite database file path",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Check full source history where supported instead of only recent items.",
    )
    parser.add_argument(
        "--body",
        action="append",
        choices=PRIORITY_BODIES,
        help="Limit to one priority body; may be repeated.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text")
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

    results = run_source_checks(
        db_path=args.db_path,
        bodies=args.body or PRIORITY_BODIES,
        recent_only=not args.full,
    )
    if args.json:
        print(json.dumps([asdict(result) for result in results], indent=2))
    else:
        print_results(results)


if __name__ == "__main__":
    main()
