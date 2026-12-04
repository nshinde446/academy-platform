"""Performance suite Celery tasks.

- ``performance.run_job``: run one background job (bulk PTM PDF). Retries a few
  times if the row isn't visible yet (enqueued right after the API commit).
- ``performance.housekeeping``: hourly — fail stuck jobs, delete expired PDFs,
  MATRIX month-end reminders + auto-close (per branch-local date).
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import select

from app.core.database.session import async_session_factory
from app.core.jobs.celery_app import celery_app
from app.core.jobs.run import run_task
from app.modules.analytics.services import matrix_service, perf_job_service
from app.modules.attendance.time_utils import get_tz
from app.modules.auth.models.auth_models import Branch

logger = logging.getLogger(__name__)


async def _run_job(job_id: str) -> str:
    async with async_session_factory() as session:
        return await perf_job_service.run(session, uuid.UUID(job_id))


@celery_app.task(name="performance.run_job", bind=True, max_retries=5)
def run_job(self, job_id: str):
    state = run_task(lambda: _run_job(job_id))
    if state == "missing":
        raise self.retry(countdown=3)
    return state


async def housekeeping_core(session, now_utc: datetime) -> dict:
    tzs = {bid: tz for bid, tz in (await session.execute(
        select(Branch.id, Branch.timezone).where(Branch.is_deleted == False)  # noqa: E712
    )).all()}

    def today_for(branch_id: uuid.UUID) -> date:
        return now_utc.astimezone(get_tz(tzs.get(branch_id))).date()

    jobs = await perf_job_service.housekeeping(session, now_utc)
    matrix = await matrix_service.month_end_sweep(session, today_for)
    return {"jobs": jobs, "matrix": matrix}


async def _housekeeping() -> dict:
    async with async_session_factory() as session:
        out = await housekeeping_core(session, datetime.now(timezone.utc))
        await session.commit()
    return out


@celery_app.task(name="performance.housekeeping")
def housekeeping():
    return run_task(_housekeeping)
