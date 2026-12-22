"""Leave carry-forward balance (DOC-20261221 §1).

Month by month, for every staff member (all departments):

    Total Available = Carry-Forward + Current Month Leave + Holidays Worked
    Remaining       = Total Available − Leave Taken

and the Remaining Balance becomes next month's Carry-Forward. No cap, no
expiry, and it can go negative (client decisions, points 1–3).

- **Opening Balance** — set by the Super Admin in Leave Settings
  (``TeacherWofOpening``): the carry-forward into the month after its
  ``as_of_date``. Without one, the balance starts at 0 in the branch's first
  payroll month that is set up.
- **Current Month Leave** — the month's weekly-off allowance from Payroll Month
  Setup: days in month − Required Days (the same figure auto-WOF uses). A month
  that is not set up uses the ``wof_required_days`` setting (default 24).
- **Holidays Worked** (point 1: add) — a holiday (timetable or Month Setup paid
  holiday) the staff member worked: full day 1, half day 0.5.
- **Leave Taken** — past days of the month (today is still running) not worked:
  absences, unworked fixed weekly offs and WOF/LEAVE, half day 0.5. Days on an
  approved Casual / Sick / Paid leave or Leave Without Pay are not counted —
  those come out of their own yearly quota (or are unpaid), not this balance.
- **Closed months** (point 4) — once the payroll month is CLOSED or LOCKED its
  figures are frozen in ``StaffLeaveMonthBalance``; editing the Opening Balance
  later only changes months that are still open. Reopening the month unfreezes
  it.
"""

from __future__ import annotations

import calendar
import math
import uuid
from datetime import date, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import StaffDailyAttendance
from app.modules.staff.models.staff_models import Staff
from app.modules.teacher.models.teacher_models import (
    StaffLeaveMonthBalance,
    TeacherWofOpening,
)
from app.modules.teacher_portal.services import config_service

_WORKED = {"PRESENT": 1.0, "LATE": 1.0, "HALF_DAY": 0.5}
_OWN_QUOTA = ("casual", "sick", "paid", "lwp")  # leave types with their own accounting
_FROZEN = ("CLOSED", "LOCKED")


def _next(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


def _r(x: float) -> float:
    return round(float(x) + 0.0, 1)


async def opening_for(session: AsyncSession, staff: Staff) -> TeacherWofOpening | None:
    """The staff member's Opening Balance (any department). Rows from before
    migration 0082 may carry only the linked teacher id."""
    owner = TeacherWofOpening.staff_id == staff.id
    if staff.linked_teacher_id is not None:
        owner = or_(owner, TeacherWofOpening.teacher_id == staff.linked_teacher_id)
    rows = (await session.execute(
        select(TeacherWofOpening).where(
            owner, TeacherWofOpening.is_deleted == False,  # noqa: E712
        )
    )).scalars().all()
    # Prefer the staff-keyed row if both exist.
    rows = sorted(rows, key=lambda o: o.staff_id != staff.id)
    return rows[0] if rows else None


async def _month_settings(session: AsyncSession, branch_id: uuid.UUID) -> dict:
    from app.modules.payroll.models.payroll_models import PayrollMonthSettings

    return {
        (s.year, s.month): s for s in (await session.execute(
            select(PayrollMonthSettings).where(
                PayrollMonthSettings.branch_id == branch_id,
                PayrollMonthSettings.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }


async def _frozen(session: AsyncSession, staff_id: uuid.UUID) -> dict:
    return {
        (r.year, r.month): r for r in (await session.execute(
            select(StaffLeaveMonthBalance).where(
                StaffLeaveMonthBalance.staff_id == staff_id,
                StaffLeaveMonthBalance.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }


async def _start(
    session: AsyncSession, staff: Staff, settings: dict,
) -> tuple[tuple[int, int], float, TeacherWofOpening | None] | None:
    """(first month counted, carry into it, opening row) — or None when there
    is nothing to count from yet."""
    opening = await opening_for(session, staff)
    if opening is not None:
        return (_next(opening.as_of_date.year, opening.as_of_date.month),
                float(opening.opening_balance), opening)
    if not settings:
        return None
    return min(settings), 0.0, None


async def _quota_cover(session: AsyncSession, staff: Staff, lo: date, hi: date) -> dict[date, float]:
    """Days in [lo, hi] on an approved leave with its own accounting
    (casual / sick / paid / LWP): {day: 1 or 0.5}."""
    from app.modules.teacher_portal.services import leave_service

    out: dict[date, float] = {}
    for lv in await leave_service._own_leaves(session, staff):
        if lv.approval_status != "approved" or lv.leave_type not in _OWN_QUOTA:
            continue
        d = max(lv.start_date, lo)
        while d <= min(lv.end_date, hi):
            out[d] = max(out.get(d, 0.0), 0.5 if lv.half_day else 1.0)
            d += timedelta(days=1)
    return out


async def _compute_month(
    session: AsyncSession, staff: Staff, year: int, month: int, *, settings, today: date,
    default_required: float,
) -> dict:
    """Current Month Leave, Holidays Worked and Leave Taken for one month
    (taken counts days up to yesterday)."""
    from app.modules.attendance.services import staff_wof_service
    from app.modules.payroll.services.calc_service import required_for

    total = calendar.monthrange(year, month)[1]
    required = required_for(settings, staff) if settings is not None else default_required
    current = float(max(0, math.floor(total - required + 1e-9)))
    lo, hi = date(year, month, 1), date(year, month, total)
    upto = min(hi, today - timedelta(days=1))
    worked_off = taken = 0.0
    if upto >= lo:
        status = {
            d: st for d, st in (await session.execute(
                select(StaffDailyAttendance.attendance_date, StaffDailyAttendance.day_status)
                .where(
                    StaffDailyAttendance.staff_id == staff.id,
                    StaffDailyAttendance.branch_id == staff.branch_id,
                    StaffDailyAttendance.attendance_date >= lo,
                    StaffDailyAttendance.attendance_date <= upto,
                    StaffDailyAttendance.is_deleted == False,  # noqa: E712
                )
            )).all()
        }
        holidays = await staff_wof_service._holidays(session, staff.branch_id, lo, hi)
        cover = await _quota_cover(session, staff, lo, upto)
        d = lo
        while d <= upto:
            st = status.get(d)
            worked = _WORKED.get(st or "", 0.0)
            if d in holidays or st in ("HOLIDAY", "HL"):
                worked_off += worked            # point 1: a worked holiday adds
            else:
                # Fixed weekly offs, absences and WOF/LEAVE use the allowance;
                # days on a leave with its own quota do not.
                taken += max(0.0, (1.0 - worked) - cover.get(d, 0.0))
            d += timedelta(days=1)
    return {
        "year": year, "month": month, "required_days": _r(required),
        "set_up": settings is not None, "current_month": _r(current),
        "worked_off_days": _r(worked_off), "taken": _r(taken),
    }


def _row(m: dict, carry: float, *, lifecycle: str | None, frozen: bool) -> dict:
    total = carry + m["current_month"] + m["worked_off_days"]
    return {
        **m,
        "carry_forward": _r(carry),
        "total_available": _r(total),
        "remaining": _r(total - m["taken"]),
        "lifecycle": lifecycle or ("OPEN" if m["set_up"] else "NOT_SET"),
        "frozen": frozen,
    }


def _from_frozen(f: StaffLeaveMonthBalance, settings) -> dict:
    m = {
        "year": f.year, "month": f.month, "required_days": _r(f.required_days),
        "set_up": True, "current_month": _r(f.current_month),
        "worked_off_days": _r(f.worked_off_days), "taken": _r(f.taken),
    }
    return _row(m, float(f.carry_forward), lifecycle=settings.lifecycle, frozen=True)


async def ledger(
    session: AsyncSession, staff: Staff, *, today: date | None = None, freeze: bool = True,
) -> list[dict]:
    """Every month from the start up to the running month, oldest first. A
    closed payroll month without a frozen row is frozen now (``freeze``)."""
    from app.modules.attendance.services import staff_wof_service

    today = today or await staff_wof_service._today(session, staff.branch_id)
    settings = await _month_settings(session, staff.branch_id)
    start = await _start(session, staff, settings)
    if start is None:
        return []
    (y, m), carry, _ = start
    frozen = await _frozen(session, staff.id)
    default_required = float(await config_service.get_value(session, "wof_required_days") or 24)

    out: list[dict] = []
    while (y, m) <= (today.year, today.month):
        st = settings.get((y, m))
        closed = st is not None and st.lifecycle in _FROZEN
        f = frozen.get((y, m))
        if closed and f is not None:
            row = _from_frozen(f, st)
        else:
            calc = await _compute_month(
                session, staff, y, m, settings=st, today=today,
                default_required=default_required,
            )
            row = _row(calc, carry, lifecycle=st.lifecycle if st else None, frozen=False)
            if closed and freeze:
                await _store(session, staff, row)
                row["frozen"] = True
        out.append(row)
        carry = row["remaining"]
        y, m = _next(y, m)
    return out


async def _store(session: AsyncSession, staff: Staff, row: dict) -> None:
    session.add(StaffLeaveMonthBalance(
        branch_id=staff.branch_id, staff_id=staff.id, year=row["year"], month=row["month"],
        required_days=row["required_days"], carry_forward=row["carry_forward"],
        current_month=row["current_month"], worked_off_days=row["worked_off_days"],
        taken=row["taken"], closing=row["remaining"],
    ))
    await session.flush()


async def balance(session: AsyncSession, staff: Staff, *, today: date | None = None) -> dict | None:
    """The staff login's Leave Summary (§1.4) for the running month, plus the
    month-by-month history. None when there is nothing to count from yet
    (no Opening Balance and no payroll month set up)."""
    months = await ledger(session, staff, today=today)
    if not months:
        return None
    opening = await opening_for(session, staff)
    cur = months[-1]
    return {
        "opening": float(opening.opening_balance) if opening else None,
        "opening_as_of": opening.as_of_date.isoformat() if opening else None,
        "year": cur["year"], "month": cur["month"], "set_up": cur["set_up"],
        "required_days": cur["required_days"],
        "carry_forward": cur["carry_forward"],
        "current_month": cur["current_month"],
        "worked_off_days": cur["worked_off_days"],
        "total_available": cur["total_available"],
        "taken": cur["taken"],
        "remaining": cur["remaining"],
        "balance": cur["remaining"],
        "months": months,
    }


# ── payroll month lifecycle hooks ────────────────────────────────────────────

async def freeze_month(session: AsyncSession, *, branch_id: uuid.UUID, year: int, month: int) -> int:
    """Called when a payroll month is CLOSED: store each active staff member's
    figures for that month (earlier closed months are frozen on the way)."""
    staff = (await session.execute(
        select(Staff).where(
            Staff.branch_id == branch_id, Staff.is_deleted == False,  # noqa: E712
            Staff.status == "active",
        )
    )).scalars().all()
    from app.modules.attendance.services import staff_wof_service

    today = await staff_wof_service._today(session, branch_id)
    n = 0
    for s in staff:
        if any((r["year"], r["month"]) == (year, month) and r["frozen"]
               for r in await ledger(session, s, today=today)):
            n += 1
    return n


async def unfreeze_month(session: AsyncSession, *, branch_id: uuid.UUID, year: int, month: int) -> None:
    """Called when a payroll month is reopened: its figures become live again."""
    for r in (await session.execute(
        select(StaffLeaveMonthBalance).where(
            StaffLeaveMonthBalance.branch_id == branch_id,
            StaffLeaveMonthBalance.year == year,
            StaffLeaveMonthBalance.month == month,
            StaffLeaveMonthBalance.is_deleted == False,  # noqa: E712
        )
    )).scalars().all():
        r.is_deleted = True
    await session.flush()
