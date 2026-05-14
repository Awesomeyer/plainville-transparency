"""
pipeline/scheduler.py — APScheduler wiring for the Plainville transparency pipeline.

Runs one job daily at a configurable hour (default 08:00 America/New_York):
  1. Scrape all three sources (BoardDocs, CivicPlus, King Philip)
  2. Summarize new unsummarized documents (up to SUMMARIZE_LIMIT)
  3. Check KP Policy Subcommittee alert
  4. On the weekly day (default: Sunday): also send the weekly digest email

Environment variables:
  DB_PATH               Path to SQLite database (default: plainville.db)
  SUMMARIZE_LIMIT       Max documents to summarize per run (default: 20)
  SCHEDULER_DAILY_HOUR  Hour to run 0–23 (default: 8)
  SCHEDULER_WEEKLY_DAY  Three-letter weekday abbreviation for digest (default: sun)

Usage:
    python -m pipeline.scheduler            # start blocking scheduler
    python -m pipeline.scheduler --run-now  # run immediately then exit
    python -m pipeline.scheduler --run-now --digest  # force digest even if not weekly day
"""

from __future__ import annotations

import argparse
import logging
import os
from datetime import date

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from dotenv import load_dotenv

from pipeline import boarddocs_scraper, kingphilip_scraper
from pipeline.civicplus_scraper import CivicPlusScraper
from pipeline.db import get_db
from pipeline.digest import EmailConfig, check_kp_alert, send_weekly_digest
from pipeline.summarize import run_summarizer

load_dotenv(override=True)

logger = logging.getLogger(__name__)

_DB_PATH = os.environ.get("DB_PATH", "plainville.db")
_SUMMARIZE_LIMIT = int(os.environ.get("SUMMARIZE_LIMIT", "20"))
_DAILY_HOUR = int(os.environ.get("SCHEDULER_DAILY_HOUR", "8"))
_WEEKLY_DAY = os.environ.get("SCHEDULER_WEEKLY_DAY", "sun").lower()[:3]
_TIMEZONE = "America/New_York"


def _is_weekly_day() -> bool:
    return date.today().strftime("%a").lower() == _WEEKLY_DAY


# ---------------------------------------------------------------------------
# Job phases — each opens/closes its own DB connection so a failure in one
# phase doesn't leave a connection open or block the next phase.
# ---------------------------------------------------------------------------


def _phase_scrape() -> None:
    logger.info("--- Phase 1: scraping (recent_only=True) ---")
    db = get_db(_DB_PATH)
    try:
        boarddocs_scraper.run(db_path=_DB_PATH, recent_only=True)
        CivicPlusScraper(db=db, recent_only=True).run()
        kingphilip_scraper.run(db_path=_DB_PATH, recent_only=True)
    finally:
        db.close()


def _phase_summarize() -> None:
    logger.info("--- Phase 2: summarizing (limit=%d) ---", _SUMMARIZE_LIMIT)
    db = get_db(_DB_PATH)
    try:
        run_summarizer(db, limit=_SUMMARIZE_LIMIT)
    finally:
        db.close()


def _phase_alert_and_digest(send_digest: bool, config: EmailConfig) -> None:
    logger.info("--- Phase 3: alert%s ---", " + digest" if send_digest else "")
    db = get_db(_DB_PATH)
    try:
        check_kp_alert(db, config)
        if send_digest:
            send_weekly_digest(db, config)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Main scheduled job
# ---------------------------------------------------------------------------


def run_job(*, force_digest: bool = False) -> None:
    """
    Full pipeline run. Sends weekly digest if today is the configured weekly
    day or *force_digest* is True.
    """
    send_digest = force_digest or _is_weekly_day()
    logger.info(
        "=== Pipeline run starting (digest=%s) ===",
        "yes" if send_digest else "no",
    )

    try:
        _phase_scrape()
    except Exception:
        logger.exception("Scrape phase failed — continuing to summarize")

    try:
        _phase_summarize()
    except Exception:
        logger.exception("Summarize phase failed — continuing to alert/digest")

    try:
        config = EmailConfig.from_env()
    except ValueError as exc:
        logger.error("Email config missing (%s) — skipping alert/digest", exc)
        return

    try:
        _phase_alert_and_digest(send_digest, config)
    except Exception:
        logger.exception("Alert/digest phase failed")

    logger.info("=== Pipeline run complete ===")


# ---------------------------------------------------------------------------
# Scheduler setup
# ---------------------------------------------------------------------------


def build_scheduler() -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone=_TIMEZONE)
    scheduler.add_job(
        run_job,
        CronTrigger(hour=_DAILY_HOUR, timezone=_TIMEZONE),
        id="daily_pipeline",
        name=f"Daily pipeline ({_DAILY_HOUR:02d}:00 {_TIMEZONE}; digest on {_WEEKLY_DAY})",
        misfire_grace_time=3600,
    )
    return scheduler


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the Plainville transparency pipeline on a daily schedule.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--run-now",
        action="store_true",
        help="Execute the pipeline immediately and exit (no scheduler started)",
    )
    parser.add_argument(
        "--digest",
        action="store_true",
        help="Force weekly digest email even if today is not the configured weekly day",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if args.run_now:
        run_job(force_digest=args.digest)
        return

    scheduler = build_scheduler()
    logger.info(
        "Scheduler starting — daily at %02d:00 %s, digest on %s",
        _DAILY_HOUR,
        _TIMEZONE,
        _WEEKLY_DAY,
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped")


if __name__ == "__main__":
    main()
