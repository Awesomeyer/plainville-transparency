"""
pipeline/scheduler.py — APScheduler wiring for the Plainville transparency pipeline.

Runs one job daily at a configurable hour (default 08:00 America/New_York):
  1. Scrape all three sources (BoardDocs, CivicPlus, King Philip)
  2. Summarize new unsummarized documents (up to SUMMARIZE_LIMIT)
  3. Check KP Policy Subcommittee alert
  4. Send a digest if there are unsent summaries or videos

Environment variables:
  DB_PATH               Path to SQLite database (default: plainville.db)
  SUMMARIZE_LIMIT       Max documents to summarize per run (default: 20)
  SCHEDULER_DAILY_HOUR  Hour to run 0–23 (default: 8)

Usage:
    python -m pipeline.scheduler            # start blocking scheduler
    python -m pipeline.scheduler --run-now  # run immediately then exit
    python -m pipeline.scheduler --run-now --digest  # deprecated; digest is checked daily
"""

from __future__ import annotations

import argparse
import logging
import os
from dataclasses import dataclass

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from dotenv import load_dotenv

from pipeline import boarddocs_scraper, kingphilip_scraper
from pipeline.civicplus_scraper import CivicPlusScraper
from pipeline.db import get_db
from pipeline.digest import EmailConfig, check_kp_alert, send_weekly_digest
from pipeline.kp_videos import discover_kp_meeting_videos
from pipeline.northtv_videos import discover_northtv_meeting_videos
from pipeline.source_checks import SourceCheckResult, make_run_id
from pipeline.summarize import run_summarizer

load_dotenv(override=True)

logger = logging.getLogger(__name__)

_DB_PATH = os.environ.get("DB_PATH", "plainville.db")
_SUMMARIZE_LIMIT = int(os.environ.get("SUMMARIZE_LIMIT", "20"))
_SCHEDULED_SUMMARIZE_RETRY_DAYS = int(os.environ.get("SCHEDULED_SUMMARIZE_RETRY_DAYS", "30"))
_DAILY_HOUR = int(os.environ.get("SCHEDULER_DAILY_HOUR", "8"))
_TIMEZONE = "America/New_York"
_CIVICPLUS_SCHEDULED_BODIES = ("Select Board", "Planning Board")
_SCHEDULED_SUMMARY_BODIES = (
    "King Philip School Committee",
    "Plainville School Committee",
    "Select Board",
    "Planning Board",
)
_EXPECTED_SOURCE_CHECK_BODIES = frozenset(_SCHEDULED_SUMMARY_BODIES)


@dataclass(frozen=True)
class SchedulerRunStatus:
    failed_phases: tuple[str, ...] = ()
    source_check_count: int = 0
    missing_source_check_bodies: tuple[str, ...] = ()
    failed_source_check_bodies: tuple[str, ...] = ()
    email_config_missing: bool = False

    @property
    def ok(self) -> bool:
        return not self.failed_phases

    @property
    def exit_code(self) -> int:
        return 0 if self.ok else 1


# ---------------------------------------------------------------------------
# Job phases — each opens/closes its own DB connection so a failure in one
# phase doesn't leave a connection open or block the next phase.
# ---------------------------------------------------------------------------


def _phase_scrape() -> list[SourceCheckResult]:
    logger.info("--- Phase 1: scraping (recent_only=True) ---")
    source_check_run_id = make_run_id()
    results: list[SourceCheckResult] = []
    db = get_db(_DB_PATH)
    try:
        results.append(
            boarddocs_scraper.run(
                db_path=_DB_PATH,
                recent_only=True,
                run_id=source_check_run_id,
            )
        )
        for body_slug in _CIVICPLUS_SCHEDULED_BODIES:
            civicplus = CivicPlusScraper(db=db, body_filter=body_slug, recent_only=True)
            civicplus.run()
            results.extend(civicplus.record_source_checks(run_id=source_check_run_id))
        results.append(
            kingphilip_scraper.run(
                db_path=_DB_PATH,
                recent_only=True,
                run_id=source_check_run_id,
            )
        )
    finally:
        db.close()
    return results


def _phase_summarize() -> None:
    logger.info(
        "--- Phase 2: summarizing priority bodies (limit=%d each, retry_days=%d) ---",
        _SUMMARIZE_LIMIT,
        _SCHEDULED_SUMMARIZE_RETRY_DAYS,
    )
    db = get_db(_DB_PATH)
    failed_bodies: list[str] = []
    try:
        for body_slug in _SCHEDULED_SUMMARY_BODIES:
            try:
                run_summarizer(
                    db,
                    body_slug=body_slug,
                    limit=_SUMMARIZE_LIMIT,
                    fetched_within_days=_SCHEDULED_SUMMARIZE_RETRY_DAYS,
                )
            except Exception:
                logger.exception("Summarize failed for %s; continuing", body_slug)
                failed_bodies.append(body_slug)
    finally:
        db.close()
    if failed_bodies:
        raise RuntimeError("Summarize failed for: " + ", ".join(failed_bodies))


def _phase_video_discovery() -> None:
    logger.info("--- Phase 3: discovering meeting videos ---")
    db = get_db(_DB_PATH)
    try:
        discover_kp_meeting_videos(db)
        discover_northtv_meeting_videos(db)
    finally:
        db.close()


def _phase_alert_and_digest(send_digest: bool, config: EmailConfig) -> None:
    logger.info("--- Phase 4: alert%s ---", " + digest" if send_digest else "")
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


def _source_check_evidence_failures(
    results: list[SourceCheckResult],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    by_body = {result.body_slug: result for result in results}
    missing = tuple(sorted(_EXPECTED_SOURCE_CHECK_BODIES - set(by_body)))
    failed = tuple(
        sorted(
            result.body_slug
            for result in results
            if result.body_slug in _EXPECTED_SOURCE_CHECK_BODIES
            and result.status not in {"success", "partial"}
        )
    )
    return missing, failed


def run_job(*, force_digest: bool = False) -> SchedulerRunStatus:
    """
    Full pipeline run. The digest phase runs daily and sends only when there
    are unsent summaries or videos.
    """
    send_digest = True
    logger.info(
        "=== Pipeline run starting (digest=%s) ===",
        "yes" if send_digest else "no",
    )
    failed_phases: list[str] = []
    source_check_results: list[SourceCheckResult] = []
    missing_source_check_bodies: tuple[str, ...] = ()
    failed_source_check_bodies: tuple[str, ...] = ()
    email_config_missing = False

    try:
        source_check_results = _phase_scrape()
    except Exception:
        logger.exception("Scrape phase failed; continuing to summarize")
        failed_phases.append("scrape")
    else:
        missing_source_check_bodies, failed_source_check_bodies = _source_check_evidence_failures(
            source_check_results
        )
        if missing_source_check_bodies or failed_source_check_bodies:
            logger.error(
                "Source-check evidence incomplete (missing=%s, failed=%s)",
                ", ".join(missing_source_check_bodies) or "none",
                ", ".join(failed_source_check_bodies) or "none",
            )
            failed_phases.append("source_check_evidence")

    try:
        _phase_summarize()
    except Exception:
        logger.exception("Summarize phase failed; continuing to alert/digest")
        failed_phases.append("summarize")

    try:
        _phase_video_discovery()
    except Exception:
        logger.exception("KP video discovery phase failed; continuing to alert/digest")
        failed_phases.append("video_discovery")

    try:
        config = EmailConfig.from_env()
    except ValueError as exc:
        logger.error("Email config missing (%s); skipping alert/digest", exc)
        email_config_missing = True
        status = SchedulerRunStatus(
            failed_phases=tuple(failed_phases),
            source_check_count=len(source_check_results),
            missing_source_check_bodies=missing_source_check_bodies,
            failed_source_check_bodies=failed_source_check_bodies,
            email_config_missing=email_config_missing,
        )
        logger.info("=== Pipeline run complete (ok=%s) ===", status.ok)
        return status

    try:
        _phase_alert_and_digest(send_digest, config)
    except Exception:
        logger.exception("Alert/digest phase failed")
        failed_phases.append("alert_digest")

    status = SchedulerRunStatus(
        failed_phases=tuple(failed_phases),
        source_check_count=len(source_check_results),
        missing_source_check_bodies=missing_source_check_bodies,
        failed_source_check_bodies=failed_source_check_bodies,
        email_config_missing=email_config_missing,
    )
    logger.info("=== Pipeline run complete (ok=%s) ===", status.ok)
    return status


# ---------------------------------------------------------------------------
# Scheduler setup
# ---------------------------------------------------------------------------


def build_scheduler() -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone=_TIMEZONE)
    scheduler.add_job(
        run_job,
        CronTrigger(hour=_DAILY_HOUR, timezone=_TIMEZONE),
        id="daily_pipeline",
        name=f"Daily pipeline ({_DAILY_HOUR:02d}:00 {_TIMEZONE}; digest daily)",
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
        help="Deprecated; digest is checked daily and sends only unsent items",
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
        status = run_job(force_digest=args.digest)
        raise SystemExit(status.exit_code)

    scheduler = build_scheduler()
    logger.info(
        "Scheduler starting: daily at %02d:00 %s; digest daily when unsent items exist",
        _DAILY_HOUR,
        _TIMEZONE,
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped")


if __name__ == "__main__":
    main()
