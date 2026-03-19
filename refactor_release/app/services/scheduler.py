from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import get_settings
from app.database import db_session
from app.services.budget_service import BudgetService

log = logging.getLogger(__name__)


class SchedulerService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.scheduler = BackgroundScheduler(timezone=self.settings.timezone)

    def start(self) -> None:
        self.scheduler.add_job(self._rollover_job, CronTrigger(day_of_week="mon", hour=0, minute=5), id="budget_rollover")
        self.scheduler.start()
        log.info("scheduler started")

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    @staticmethod
    def _rollover_job() -> None:
        with db_session() as db:
            created = BudgetService(db).rollover_all_chats()
            log.info("weekly rollover created %s records", created)

