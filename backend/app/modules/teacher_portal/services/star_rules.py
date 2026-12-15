"""Automatic Star award + deductions (Feature Spec DOC-20261212 §6).

Two pure pieces and one loader:

- :func:`item_stars` — what one item's chosen value is worth
  (count × star value, Yes / Done = star value once).
- :func:`total` — the Final Total Star with its breakdown (earned, deducted,
  one line per scoring item).
- :func:`detect` — the deductions the system can see for a teacher on a day,
  from attendance, leave and the timetable:

  ========================  ====================================================
  INFORMED_LEAVE (−1)       a leave covering the day, applied before 9:00 PM the
                            previous evening
  UNINFORMED_LEAVE (−2)     a leave applied later than that, or absent on a day
                            with lectures and no leave at all
  LATE_ENTRY (−1 each)      a lecture they took that started after its time
  OFF_LECTURE (−1 each)     a scheduled lecture they did not take (no-show, or
                            taken by someone else) on a day without leave
  SHORT_LECTURE (−1 each)   a lecture they took that ended before its time
  NO_PUNCH (−1)             punched in but no punch out (once the day is over),
                            or took lectures without punching in
  ========================  ====================================================

  A WOF/LEAVE (weekly off) is not a leave deduction. On a leave day the
  lecture / punch deductions are not added on top.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import StaffDailyAttendance
from app.modules.attendance.time_utils import day_bounds, get_tz
from app.modules.staff.models.staff_models import Staff
from app.modules.teacher_portal.services import assessment_catalog as cat

INFORM_CUTOFF = time(21, 0)  # 9:00 PM on the previous day
_YES = ("yes", "done")


def _num(value: str | None) -> float | None:
    raw = (value or "").strip().rstrip("+")
    try:
        return float(raw)
    except ValueError:
        return None


def item_stars(star_value: float | None, value: str | None) -> float:
    """Stars for one item's value. Count → count × value; Yes/Done → value;
    Partially Done → half; anything else → 0."""
    sv = float(star_value or 0)
    if not sv or value is None:
        return 0.0
    n = _num(value)
    if n is not None:
        return n * sv
    v = value.strip().lower()
    if v in _YES:
        return sv
    if v == "partially done":
        return sv / 2
    return 0.0


def total(items: list, values: dict) -> dict:
    """``items``: AssessmentItemMaster rows; ``values``: {item_id: value}.
    Returns {total, earned, deducted, lines}."""
    earned = deducted = 0.0
    lines = []
    for it in items:
        val = values.get(it.id)
        stars = item_stars(it.star_value, val)
        if not stars:
            continue
        if stars > 0:
            earned += stars
        else:
            deducted += stars
        lines.append({"item_id": str(it.id), "item": it.item_name, "value": val,
                      "stars": stars, "source": source_of(it)})
    return {"total": round(earned + deducted, 1), "earned": round(earned, 1),
            "deducted": round(deducted, 1), "lines": lines}


def source_of(it) -> str:
    if it.auto_key in cat.SYSTEM_KEYS:
        return "SYSTEM"
    if it.auto_key == cat.APPROVER:
        return "APPROVER"
    return "TEACHER"


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _minute(dt: datetime) -> datetime:
    return dt.replace(second=0, microsecond=0)


async def detect(session: AsyncSession, *, staff: Staff, day: date) -> dict[str, int]:
    """{auto_key: count} the system sees for ``staff`` on ``day`` (pure reads)."""
    from app.modules.attendance.services.daily_service import branch_timezone
    from app.modules.lectures.models.lecture_models import Lecture
    from app.modules.teacher_portal.services import leave_service

    tz_name = await branch_timezone(session, staff.branch_id)
    tz = get_tz(tz_name)
    today = datetime.now(timezone.utc).astimezone(tz).date()
    out = {k: 0 for k in cat.SYSTEM_KEYS}

    # Leave covering the day (pending or approved), weekly-off leave excluded.
    leave = None
    for lv in await leave_service._own_leaves(session, staff):
        if (lv.approval_status in ("pending", "approved") and lv.leave_type != "wof"
                and lv.start_date <= day <= lv.end_date):
            leave = lv
            break
    cutoff = datetime.combine(day - timedelta(days=1), INFORM_CUTOFF, tzinfo=tz)
    if leave is not None:
        applied = _utc(leave.created_at)
        informed = applied is not None and applied <= cutoff
        out[cat.AUTO_INFORMED_LEAVE if informed else cat.AUTO_UNINFORMED_LEAVE] = 1
        if not leave.half_day:
            return out

    row = (await session.execute(
        select(StaffDailyAttendance).where(
            StaffDailyAttendance.staff_id == staff.id,
            StaffDailyAttendance.branch_id == staff.branch_id,
            StaffDailyAttendance.attendance_date == day,
            StaffDailyAttendance.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    punched_in = row is not None and row.first_in is not None

    lectures = []
    tid = staff.linked_teacher_id
    if tid is not None:
        lo, hi = day_bounds(day, tz_name)
        lectures = list((await session.execute(
            select(Lecture).where(
                Lecture.branch_id == staff.branch_id,
                Lecture.scheduled_start >= lo,
                Lecture.scheduled_start < hi,
                Lecture.is_deleted == False,  # noqa: E712
                Lecture.lecture_status != "cancelled",
                or_(Lecture.teacher_id == tid, Lecture.actual_teacher_id == tid),
            )
        )).scalars().all())

    taken = [lec for lec in lectures
             if (lec.actual_teacher_id or lec.teacher_id) == tid
             and lec.lecture_status != "no_show"]
    scheduled_mine = [lec for lec in lectures if lec.teacher_id == tid]

    if leave is None and not punched_in and scheduled_mine and not taken and day < today:
        out[cat.AUTO_UNINFORMED_LEAVE] = 1  # absent on a teaching day, no leave
        return out

    if leave is None:
        out[cat.AUTO_OFF_LECTURE] = sum(
            1 for lec in scheduled_mine
            if lec.lecture_status == "no_show"
            or (lec.actual_teacher_id is not None and lec.actual_teacher_id != tid))
    for lec in taken:
        ss, a_start = _utc(lec.scheduled_start), _utc(lec.actual_start)
        if lec.late_flag or (lec.late_flag is None and a_start and ss
                             and _minute(a_start) > _minute(ss)):
            out[cat.AUTO_LATE_ENTRY] += 1
        se, a_end = _utc(lec.scheduled_end), _utc(lec.actual_end)
        if a_end and se and _minute(a_end) < _minute(se):
            out[cat.AUTO_SHORT_LECTURE] += 1

    if punched_in and row.signoff == "MISSING" and day < today:
        out[cat.AUTO_NO_PUNCH] = 1  # no punch out
    elif not punched_in and taken:
        out[cat.AUTO_NO_PUNCH] = 1  # taught without punching in
    return out


def value_for(item, count: int) -> str:
    """Encode a detected count as the item's option value."""
    if item.input_type == "DEDUCTION" and list(item.options or []) == list(cat.DEDUCTION_YESNO):
        return "Yes" if count else "No"
    return str(count)
