"""
LinkedIn Job Apply Bot

Commands:
  python main.py            # run once
  RUN_MODE=schedule python main.py   # run every 2 hours
  JOB_URL=<url> python main.py      # test a single job URL

Environment variables:
  RUN_MODE   once (default) | schedule
  JOB_URL    LinkedIn job URL — skips search, applies to one job directly
"""

import os
import re
import sys
import time
import yaml
import logging
from logging.handlers import RotatingFileHandler
from dotenv import load_dotenv
from apscheduler.schedulers.blocking import BlockingScheduler

from src.paths import LOG_DIR, CONFIG_DIR
from src.browser import browser_page
from src.auth import ensure_logged_in
from src.search import get_job_listings
from src.tracker import init_db, already_applied, mark_applied, mark_failed, get_daily_count, get_failed_jobs
from src.handlers import EasyApplyHandler
from src.notifier import notify_applied, notify_run_summary

load_dotenv()

# Suppress Playwright's background async cleanup noise ("Future exception was never retrieved"
# / TargetClosedError) — these are teardown artifacts, not real errors.
import logging as _logging
_logging.getLogger("asyncio").setLevel(_logging.CRITICAL)

# ── Logging ────────────────────────────────────────────────────────────────────
os.makedirs(LOG_DIR, exist_ok=True)
_rot_handler = RotatingFileHandler(
    os.path.join(LOG_DIR, "bot.log"),
    maxBytes=5 * 1024 * 1024,
    backupCount=3,
)
_rot_handler.setFormatter(logging.Formatter("%(message)s"))
logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    handlers=[logging.StreamHandler(sys.stdout), _rot_handler],
)

_handler = EasyApplyHandler()


def load_config():
    with open(os.path.join(CONFIG_DIR, "profile.yaml")) as f:
        profile = yaml.safe_load(f)
    with open(os.path.join(CONFIG_DIR, "job_prefs.yaml")) as f:
        prefs = yaml.safe_load(f)
    return profile, prefs


def run_bot():
    print("\n" + "=" * 50)
    print("[bot] Starting run")
    profile, prefs = load_config()

    max_per_run = prefs["limits"]["max_applications_per_run"]
    max_per_day = prefs["limits"]["max_applications_per_day"]
    delay       = prefs["limits"]["delay_between_applications_sec"]

    daily_count = get_daily_count()
    if daily_count >= max_per_day:
        print(f"[bot] Daily limit reached ({daily_count}/{max_per_day}). Skipping run.")
        return

    applied = skipped = failed = 0

    with browser_page() as page:
        ensure_logged_in(page)
        jobs = get_job_listings(page, prefs)
        jobs = [j for j in jobs if j.get("apply_type", "easy_apply") == "easy_apply"]
        print(f"[bot] Jobs queued: {len(jobs)}")

        for job in jobs:
            if applied >= max_per_run:
                print(f"[bot] Run limit reached ({max_per_run}). Stopping.")
                break
            if daily_count + applied >= max_per_day:
                print("[bot] Daily limit reached. Stopping.")
                break

            if already_applied(job["job_id"]):
                skipped += 1
                continue

            success, reason = _handler.apply(page, job, profile, prefs)

            if success:
                mark_applied(job["job_id"], job["title"], job["company"], job["url"])
                notify_applied(job["title"], job["company"], job["url"])
                applied += 1
                time.sleep(delay)
            elif reason == "daily_limit_reached":
                print("[bot] LinkedIn daily limit hit — stopping run.")
                break
            elif reason.startswith("skipped"):
                skipped += 1
            else:
                mark_failed(job["job_id"], job["title"], job["company"], job["url"], reason=reason)
                failed += 1
                time.sleep(5)

    notify_run_summary(applied, skipped, failed)
    print(f"[bot] Run done. Applied: {applied} | Skipped: {skipped} | Failed: {failed}")

    failed_jobs = get_failed_jobs()
    if failed_jobs:
        print(f"\n[bot] Failed jobs ({len(failed_jobs)} total):")
        for j in failed_jobs:
            print(f"  - {j['title']} at {j['company']} | {j['failed_at']} | {j['reason']}")
            print(f"    {j['url']}")


def run_single(job_url: str):
    """Apply to one specific LinkedIn job URL — for testing."""
    print("\n" + "=" * 50)
    print(f"[pilot] Single job test: {job_url}")
    profile, prefs = load_config()

    match = re.search(r"/jobs/view/(\d+)", job_url)
    job_id = match.group(1) if match else "test-job"
    job = {"job_id": job_id, "title": "Pilot Job", "company": "Unknown", "url": job_url}

    with browser_page() as page:
        ensure_logged_in(page)
        success, reason = _handler.apply(page, job, profile, prefs=None)

    if success:
        print("[pilot] SUCCESS — application submitted.")
        notify_applied(job["title"], job["company"], job_url)
    else:
        print(f"[pilot] FAILED — {reason}")


if __name__ == "__main__":
    init_db()

    run_mode = os.getenv("RUN_MODE", "once")
    job_url  = os.getenv("JOB_URL", "")

    if job_url:
        run_single(job_url)
    elif run_mode == "once":
        run_bot()
    else:
        print("[bot] Scheduler started — runs every 2 hours. Ctrl+C to stop.")
        scheduler = BlockingScheduler()
        scheduler.add_job(run_bot, "interval", hours=2, id="linkedin_bot")
        run_bot()
        scheduler.start()
