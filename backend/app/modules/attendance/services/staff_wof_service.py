"""Automatic Weekly Off (WOF) marking in staff attendance (DOC-20261212 §3).

Each month a staff member is entitled to

    Weekly Offs = Total Days − Required Days

where Total Days is the number of days in the month and Required Days is the
month's target from Payroll Month Setup (the teaching / non-teaching target when
set, else the common one — ``payroll.calc_service.required_for``). The first
absences of the month, in date order, are shown as **WOF** up to that number;
only later absences stay **Absent**. A month that is not set up marks nothing.

What counts as an absence: a past day with no attendance (no row, or a row
marked ABSENT) that is not a holiday (timetable holiday or a paid holiday from
Month Setup) and not a fixed weekly off from the staff member's weekly-off days.
Fixed weekly offs use up the same allowance first, so the total days off in a
month never exceed Total − Required. Today is never marked (the day is still
running); the running month is marked up to yesterday.

This only changes how an absent day is *shown*. Payroll already counts present
days against Required Days, so its figures are unchanged by design.
"""

from __future__ import annotations

import calendar
import math
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import get_settings
from app.modules.attendance.models.attendance_models import StaffDailyAttendance
from app.modules.attendance.time_utils import get_tz
from app.modules.staff.models.staff_models import Staff

WOF = "WOF"
_WORKED = ("PRESENT", "LATE", "HALF_DAY")
_NOT_ABSENT = ("WO", "HOLIDAY", "HL")


def weekly_off_set(staff: Staff) -> set[int]:
    raw = (staff.weekly_off_days if staff.weekly_off_days is not None
           else get_settings().STAFF_WEEKLY_OFF_DAYS)
    return {int(p) for p in (raw or "").split(",") if p.strip().isdigit()}


def allowance(days_in_month: int, required: float, fixed_offs: int) -> int:
    """Whole WOF days left for absences: Total − Required, less the fixed weekly
    offs that already use it. Never negative."""
    return max(0, math.floor(days_in_month - required + 1e-9) - fixed_offs)


def mark_month(
    *, year: int, month: int, upto: date, allowed: int, weekly_off: set[int],
    holidays: set[date], status_by_day: dict[date, str],
) -> list[date]:
    """The absent days (date order, up to ``upto``) that become WOF. Pure."""
    if allowed <= 0:
        return []
    out: list[date] = []
    last = min(date(year, month, calendar.monthrange(year, month)[1]), upto)
    d = date(year, month, 1)
    while d <= last and len(out) < allowed:
        st = status_by_day.get(d)
        if (d not in holidays and d.weekday() not in weekly_off
                and st not in _WORKED and st not in _NOT_ABSENT):
            out.append(d)
        d += timedelta(days=1)
    return out


def _months(start: date, end: date) -> list[tuple[int, int]]:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


async def _today(session: AsyncSession, branch_id: uuid.UUID) -> date:
    from app.modules.attendance.services.daily_service import branch_timezone

    tz = get_tz(await branch_timezone(session, branch_id))
    return datetime.now(timezone.utc).astimezone(tz).date()


async def _holidays(session: AsyncSession, branch_id: uuid.UUID, lo: date, hi: date) -> set[date]:
    from app.modules.lectures.models.lecture_models import Holiday
    from app.modules.payroll.models.payroll_models import PayrollMonthHoliday

    out = set((await session.execute(
        select(Holiday.holiday_date).where(
            Holiday.branch_id == branch_id,
            Holiday.holiday_date >= lo, Holiday.holiday_date <= hi,
            Holiday.is_deleted == False,  # noqa: E712
        )
    )).scalars().all())
    out |= set((await session.execute(
        select(PayrollMonthHoliday.holiday_date).where(
            PayrollMonthHoliday.branch_id == branch_id,
            PayrollMonthHoliday.holiday_date >= lo, PayrollMonthHoliday.holiday_date <= hi,
            PayrollMonthHoliday.is_deleted == False,  # noqa: E712
        )
    )).scalars().all())
    return out


async def month_summary(
    session: AsyncSession, *, branch_id: uuid.UUID, staff: list[Staff], year: int, month: int,
    today: date | None = None,
) -> dict[uuid.UUID, dict]:
    """Per staff for one month: {allowance, required, days_in_month, set_up,
    wof_dates}. ``allowance`` is the total WOFs for the month (Total −
    Required); ``wof_dates`` the absences marked so far."""
    from app.modules.payroll.models.payroll_models import PayrollMonthSettings
    from app.modules.payroll.services.calc_service import required_for

    today = today or await _today(session, branch_id)
    total = calendar.monthrange(year, month)[1]
    lo, hi = date(year, month, 1), date(year, month, total)
    settings = (await session.execute(
        select(PayrollMonthSettings).where(
            PayrollMonthSettings.branch_id == branch_id,
            PayrollMonthSettings.year == year,
            PayrollMonthSettings.month == month,
            PayrollMonthSettings.is_deleted == False,  # noqa: E712
        )
    )).scalars().first()
    out: dict[uuid.UUID, dict] = {}
    if settings is None or not staff:
        for s in staff:
            out[s.id] = {"set_up": False, "days_in_month": total, "required": None,
                         "allowance": 0, "wof_dates": []}
        return out

    upto = min(hi, today - timedelta(days=1))
    status: dict[uuid.UUID, dict[date, str]] = {}
    holidays: set[date] = set()
    if upto >= lo:
        for sid, d, st in (await session.execute(
            select(StaffDailyAttendance.staff_id, StaffDailyAttendance.attendance_date,
                   StaffDailyAttendance.day_status).where(
                StaffDailyAttendance.branch_id == branch_id,
                StaffDailyAttendance.staff_id.in_([s.id for s in staff]),
                StaffDailyAttendance.attendance_date >= lo,
                StaffDailyAttendance.attendance_date <= upto,
                StaffDailyAttendance.is_deleted == False,  # noqa: E712
            )
        )).all():
            status.setdefault(sid, {})[d] = st
        holidays = await _holidays(session, branch_id, lo, hi)

    for s in staff:
        required = required_for(settings, s)
        weekly_off = weekly_off_set(s)
        fixed = sum(1 for n in range(1, total + 1)
                    if date(year, month, n).weekday() in weekly_off)
        allowed = allowance(total, required, fixed)
        days = mark_month(
            year=year, month=month, upto=upto, allowed=allowed, weekly_off=weekly_off,
            holidays=holidays,
            status_by_day=status.get(s.id, {}),
        ) if upto >= lo else []
        out[s.id] = {
            "set_up": True, "days_in_month": total, "required": required,
            "allowance": max(0, math.floor(total - required + 1e-9)),
            "absence_allowance": allowed, "wof_dates": days,
        }
    return out


async def wof_dates(
    session: AsyncSession, *, branch_id: uuid.UUID, staff: list[Staff], start: date, end: date,
) -> dict[uuid.UUID, set[date]]:
    """{staff_id: absent dates in [start, end] shown as WOF}. Each month is
    walked from its 1st so the "first absences" order is right even when the
    window starts mid-month."""
    out: dict[uuid.UUID, set[date]] = {s.id: set() for s in staff}
    if not staff or start > end:
        return out
    today = await _today(session, branch_id)
    for y, m in _months(start, end):
        for sid, info in (await month_summary(
            session, branch_id=branch_id, staff=staff, year=y, month=m, today=today,
        )).items():
            out[sid].update(d for d in info["wof_dates"] if start <= d <= end)
    return out
