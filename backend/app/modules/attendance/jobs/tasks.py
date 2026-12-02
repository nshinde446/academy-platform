"""Celery tasks for day-attendance.

The scheduling decision (which branches are 'due' for a sweep right now) is a
pure function so it's unit-testable without Celery or Redis. The async sweep
core takes an injected session so tests drive it against the test DB.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import async_session_factory
from app.core.jobs.celery_app import celery_app
from app.core.jobs.run import run_task
from app.modules.attendance.services import daily_service
from app.modules.attendance.time_utils import get_tz
from app.modules.auth.models.auth_models import Branch
from app.modules.notifications.repositories import notification_repository

logger = logging.getLogger(__name__)

# The nightly sweep runs during this local hour (nominal 23:30). Beat fires
# every 15 min; whichever firing lands in 23:00–23:59 local triggers it, and the
# sweep is idempotent so extra firings in the window are no-ops.
SWEEP_LOCAL_HOUR = 23


def is_branch_due(now_utc: datetime, tz_name: str | None) -> tuple[bool, date]:
    """(is this branch in its sweep hour now?, the branch-local date to sweep)."""
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    local = now_utc.astimezone(get_tz(tz_name))
    return local.hour == SWEEP_LOCAL_HOUR, local.date()


async def sweep_due_branches(
    session: AsyncSession, now_utc: datetime
) -> list[tuple[uuid.UUID, date, int]]:
    """Run the absent sweep for every branch currently in its local sweep hour.

    Returns (branch_id, local_date, num_marked_absent) per swept branch.
    """
    branches = (await session.execute(
        select(Branch.id, Branch.timezone).where(Branch.is_deleted == False)
    )).all()

    swept: list[tuple[uuid.UUID, date, int]] = []
    for branch_id, tz_name in branches:
        due, local_date = is_branch_due(now_utc, tz_name)
        if not due:
            continue
        created = await daily_service.run_absent_sweep(
            session, branch_id=branch_id, day=local_date, tz_name=tz_name
        )
        # Daily parent digest, only for branches that switched it on. Runs after
        # the sweep so every student has a resolved day status. Side-effect of
        # the sweep run; kept out of the return tuple to preserve its contract.
        settings = await notification_repository.get_settings(session, branch_id)
        if settings and settings.daily_digest_enabled:
            events = await daily_service.run_daily_digest(
                session, branch_id=branch_id, day=local_date,
                scope=settings.daily_digest_scope, tz_name=tz_name,
            )
            logger.info(
                "daily digest emitted: branch=%s day=%s scope=%s count=%d",
                branch_id, local_date, settings.daily_digest_scope, len(events),
            )
        swept.append((branch_id, local_date, len(created)))
    return swept


async def _run_nightly_sweep(now_utc: datetime | None = None):
    now = now_utc or datetime.now(timezone.utc)
    async with async_session_factory() as session:
        result = await sweep_due_branches(session, now)
        await session.commit()
    return [(str(b), d.isoformat(), n) for b, d, n in result]


@celery_app.task(name="attendance.nightly_absent_sweep")
def nightly_absent_sweep():
    """Beat entrypoint — marks absent for branches at their local 23:30."""
    return run_task(_run_nightly_sweep)


# ── Per-lecture-end absent notify (120 min after a student's last class) ──────
# Unlike the nightly sweep, this fires throughout the day: every branch is checked
# each run, and the service only finalizes students whose LAST scheduled lecture
# ended >= the delay ago (so morning batches notify in the afternoon, afternoon
# batches in the evening). Idempotent + WhatsApp-gated per batch. Beat fires every
# 15 min; the delay window makes the exact firing time non-critical.
POST_LECTURE_DELAY_MIN = 120


async def run_post_lecture_notify(
    session: AsyncSession, now_utc: datetime
) -> list[tuple[uuid.UUID, int]]:
    """Finalize + notify absent for every branch whose students have a lecture
    that ended >= POST_LECTURE_DELAY_MIN ago. Returns (branch_id, count) per branch."""
    branches = (await session.execute(
        select(Branch.id, Branch.timezone).where(Branch.is_deleted == False)
    )).all()
    out: list[tuple[uuid.UUID, int]] = []
    for branch_id, tz_name in branches:
        created = await daily_service.notify_absent_after_last_lecture(
            session, branch_id=branch_id, now=now_utc,
            delay_min=POST_LECTURE_DELAY_MIN, tz_name=tz_name,
        )
        if created:
            out.append((branch_id, len(created)))
    return out


async def _run_post_lecture_notify(now_utc: datetime | None = None):
    now = now_utc or datetime.now(timezone.utc)
    async with async_session_factory() as session:
        result = await run_post_lecture_notify(session, now)
        await session.commit()
    return [(str(b), n) for b, n in result]


@celery_app.task(name="attendance.post_lecture_absent_notify")
def post_lecture_absent_notify():
    """Beat entrypoint — mark+notify absent 120 min after a student's last lecture."""
    return run_task(_run_post_lecture_notify)


# ── Morning lecture reminders ───────────────────────────────────────────────
# A "your lectures today" parent/student notification, emitted once each morning
# per branch. Beat fires every 15 min; whichever firing lands in this local hour
# triggers it, and the emitter is idempotent per student per day so extra firings
# in the window are no-ops.
REMINDER_LOCAL_HOUR = 7


def is_branch_due_for_reminder(
    now_utc: datetime, tz_name: str | None
) -> tuple[bool, date]:
    """(is this branch in its reminder hour now?, the branch-local date)."""
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    local = now_utc.astimezone(get_tz(tz_name))
    return local.hour == REMINDER_LOCAL_HOUR, local.date()


async def send_lecture_reminders_for_due_branches(
    session: AsyncSession, now_utc: datetime
) -> list[tuple[uuid.UUID, date, int]]:
    """Emit lecture reminders for every branch in its local reminder hour that has
    the WhatsApp master toggle on. Returns (branch_id, local_date, count) per branch.

    Gated on the branch master toggle so reminder events aren't produced (and don't
    pile up as undeliverable queue rows) for branches that haven't enabled WhatsApp.
    """
    branches = (await session.execute(
        select(Branch.id, Branch.timezone).where(Branch.is_deleted == False)
    )).all()

    out: list[tuple[uuid.UUID, date, int]] = []
    for branch_id, tz_name in branches:
        due, local_date = is_branch_due_for_reminder(now_utc, tz_name)
        if not due:
            continue
        settings = await notification_repository.get_settings(session, branch_id)
        if not (settings and settings.whatsapp_enabled):
            continue
        events = await daily_service.run_lecture_reminders(
            session, branch_id=branch_id, day=local_date, tz_name=tz_name
        )
        logger.info(
            "lecture reminders emitted: branch=%s day=%s count=%d",
            branch_id, local_date, len(events),
        )
        out.append((branch_id, local_date, len(events)))
    return out


async def _run_lecture_reminders(now_utc: datetime | None = None):
    now = now_utc or datetime.now(timezone.utc)
    async with async_session_factory() as session:
        result = await send_lecture_reminders_for_due_branches(session, now)
        await session.commit()
    return [(str(b), d.isoformat(), n) for b, d, n in result]


@celery_app.task(name="notifications.lecture_reminders")
def lecture_reminders():
    """Beat entrypoint — morning 'your lectures today' reminders per branch."""
    return run_task(_run_lecture_reminders)


async def _rebuild_one(student_id: uuid.UUID, branch_id: uuid.UUID, day: date):
    async with async_session_factory() as session:
        await daily_service.rebuild_daily(
            session, student_id=student_id, branch_id=branch_id, day=day
        )
        await session.commit()


@celery_app.task(name="attendance.rebuild_student_day")
def rebuild_student_day(student_id: str, branch_id: str, day_iso: str):
    """Near-real-time: recompute one student's day after a punch ingest."""
    return run_task(
        lambda: _rebuild_one(uuid.UUID(student_id), uuid.UUID(branch_id), date.fromisoformat(day_iso))
    )


# ── Range recompute (background) ─────────────────────────────────────────────
# A full-range recompute (e.g. 30 days after a classification-rule change) is far
# too long for an HTTP request — the prod gateway cuts requests at ~30s. It runs
# here instead: the endpoint enqueues this task and polls its state. The service
# call is batched (no per-row N+1), so even a month finishes in one task run.


async def _run_recompute_range(branch_id: uuid.UUID, start: date, end: date) -> int:
    async with async_session_factory() as session:
        n = await daily_service.recompute_range(
            session, branch_id=branch_id, start=start, end=end
        )
        await session.commit()
    return n


@celery_app.task(name="attendance.recompute_range")
def recompute_range(branch_id: str, start_iso: str, end_iso: str) -> dict:
    """Recompute PRESENT/LATE for every student-day in [start, end] from punches.
    Returns {recomputed, branch_id, start, end} — the task result the status
    endpoint reads back."""
    n = run_task(
        lambda: _run_recompute_range(
            uuid.UUID(branch_id),
            date.fromisoformat(start_iso),
            date.fromisoformat(end_iso),
        )
    )
    return {
        "recomputed": n, "branch_id": branch_id, "start": start_iso, "end": end_iso,
    }


# ── eTimeOffice cloud poll ──────────────────────────────────────────────────
# eTimeOffice is pull-based (their cloud holds the punches), so unlike BioMax
# (which pushes) we poll it on a schedule. The job re-pulls a short lookback
# window every tick; ingest dedup makes the overlap harmless.


async def _run_eto_poll() -> dict:
    from app.core.config.settings import get_settings
    from app.modules.attendance.integrations.etimeoffice import service as eto_service

    settings = get_settings()
    if not settings.ETO_ENABLED or not settings.ETO_BRANCH_ID:
        return {"skipped": "eTimeOffice disabled or ETO_BRANCH_ID unset"}

    branch_id = uuid.UUID(settings.ETO_BRANCH_ID)
    async with async_session_factory() as session:
        summary = await eto_service.sync_recent(session, branch_id=branch_id)
        await session.commit()
    return summary


@celery_app.task(name="attendance.etimeoffice_poll")
def etimeoffice_poll():
    """Beat entrypoint — pull recent eTimeOffice punches for the configured branch."""
    return run_task(_run_eto_poll)


# ── SmartOffice cloud poll ──────────────────────────────────────────────────
# SmartOffice is pull-based (the ZKTeco devices push to its server, we poll its
# REST API), so like eTimeOffice we poll a short lookback window every tick. The
# tighter the beat interval, the closer to real time; ingest dedup makes the
# overlap between polls harmless.


async def _run_smartoffice_poll() -> dict:
    from app.core.config.settings import get_settings
    from app.modules.attendance.integrations.smartoffice import service as so_service

    settings = get_settings()
    if not settings.SMARTOFFICE_ENABLED or not settings.SMARTOFFICE_BRANCH_ID:
        return {"skipped": "SmartOffice disabled or SMARTOFFICE_BRANCH_ID unset"}

    branch_id = uuid.UUID(settings.SMARTOFFICE_BRANCH_ID)
    async with async_session_factory() as session:
        summary = await so_service.sync_recent(session, branch_id=branch_id)
        await session.commit()
    return summary


@celery_app.task(name="attendance.smartoffice_poll")
def smartoffice_poll():
    """Beat entrypoint — pull recent SmartOffice punches for the configured branch."""
    return run_task(_run_smartoffice_poll)


# ── Staff attendance policy refresh (Staff Attendance & Late Fine FRS) ───────
# A day is judged when its punches arrive, but a teacher's first lecture can be
# rescheduled, marked no-show or handed to a substitute later that same day.
# Hourly, re-judge every staff-day of the branch-local TODAY; in the first local
# hour also finalise YESTERDAY (late no-show marks). Older days are never touched
# here — FRS §9: past records change only on an explicit admin recalculation.


def staff_refresh_days(now_utc: datetime, tz_name: str | None) -> list[date]:
    """The branch-local days the hourly refresh re-judges right now."""
    from datetime import timedelta

    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    local = now_utc.astimezone(get_tz(tz_name))
    days = [local.date()]
    if local.hour == 0:
        days.insert(0, local.date() - timedelta(days=1))
    return days


async def run_staff_policy_refresh(
    session: AsyncSession, now_utc: datetime
) -> list[tuple[uuid.UUID, int]]:
    from app.modules.attendance.services import staff_policy_service

    branches = (await session.execute(
        select(Branch.id, Branch.timezone).where(Branch.is_deleted == False)  # noqa: E712
    )).all()
    out: list[tuple[uuid.UUID, int]] = []
    for branch_id, tz_name in branches:
        days = staff_refresh_days(now_utc, tz_name)
        res = await staff_policy_service.recalculate(
            session, branch_id=branch_id, start=days[0], end=days[-1],
        )
        out.append((branch_id, res["evaluated"]))
    return out


async def _run_staff_policy_refresh(now_utc: datetime | None = None):
    now = now_utc or datetime.now(timezone.utc)
    async with async_session_factory() as session:
        result = await run_staff_policy_refresh(session, now)
        await session.commit()
    return [(str(b), n) for b, n in result]


@celery_app.task(name="attendance.staff_policy_refresh")
def staff_policy_refresh():
    """Beat entrypoint — hourly re-judge of today's staff days."""
    return run_task(_run_staff_policy_refresh)
