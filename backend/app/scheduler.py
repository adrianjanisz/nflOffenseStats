"""Background refresh schedule (runs inside the API process)."""
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from . import config
from .ingest import run_all

log = logging.getLogger("scheduler")
_scheduler: BackgroundScheduler | None = None


def _refresh() -> None:
    run_all.run(config.DEFAULT_SEASON)


def start() -> None:
    global _scheduler
    if _scheduler or not config.SCHEDULER_ENABLED:
        return
    s = BackgroundScheduler(timezone=config.TIMEZONE)
    # Every morning: nflverse publishes overnight after games.
    s.add_job(_refresh, CronTrigger(hour=7, minute=0, timezone=config.TIMEZONE), id="daily")
    # Extra runs after Monday Night Football once stat corrections settle.
    s.add_job(_refresh, CronTrigger(day_of_week="tue,wed", hour=13, minute=0,
                                    timezone=config.TIMEZONE), id="post_mnf")
    # Friday evening: final injury report game statuses (Out/Doubtful/Questionable) are out by then.
    s.add_job(_refresh, CronTrigger(day_of_week="fri", hour=18, minute=0, timezone=config.TIMEZONE),
              id="friday_injuries")
    s.start()
    _scheduler = s
    log.info("scheduler started: %s", [str(j.trigger) for j in s.get_jobs()])


def stop() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
