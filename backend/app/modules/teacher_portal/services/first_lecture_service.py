"""Teacher First Lecture Time for the day (Feature Spec DOC-20261212 §5).

A teacher whose day differs from the regular timetable (e.g. regular first
lecture 8:00 AM, today 10:00 AM) sets that day's First Lecture Time. The late
fine engine (``staff_policy_service``) then judges the day against it, and it is
the "First Lecture Time" printed in the Late Fine Report (§1).

Rules (chosen so the setting cannot be used to dodge a fine):
- Teaching staff only.
- Today or a future date, up to ``MAX_DAYS_AHEAD`` ahead.
- For today it can be set, changed or removed only while the day's current
  first lecture time (the one already set, else the timetable's) has not
  passed. Once it has, the day is judged as it stands.
- One time per teacher per day; setting again replaces it.
- The admins are notified, and the day is re-judged at once if already punched.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import StaffFirstLectureSetting
from app.modules.attendance.services import daily_service
from app.modules.attendance.services import staff_policy_service as policy
from app.modules.attendance.time_utils import get_tz, parse_hhmm
from app.modules.audit.services import audit_service
from app.modules.staff.models.staff_models import Staff
from app.modules.teacher_portal.services import admin_notify, leave_service

MAX_DAYS_AHEAD = 30
REASON_MAX = 300
HISTORY_DAYS = 30


def _name(s: Staff) -> str:
    return f"{s.first_name} {s.last_name}".strip()


def _teacher(s: Staff) -> None:
    if s.staff_type != policy.TEACHING:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="First Lecture Time is for teaching staff only.",
        )


async def _setting(
    session: AsyncSession, staff_id: uuid.UUID, day: date
) -> StaffFirstLectureSetting | None:
    return (await session.execute(
        select(StaffFirstLectureSetting).where(
            StaffFirstLectureSetting.staff_id == staff_id,
            StaffFirstLectureSetting.lecture_date == day,
            StaffFirstLectureSetting.is_deleted == False,  # noqa: E712
        )
    )).scalars().first()


async def _regular_times(
    session: AsyncSession, s: Staff, start: date, end: date, tz_name: str,
) -> dict[date, str]:
    """{day: "HH:MM"} of the timetable's first lecture for each day."""
    ctx = await policy.PolicyContext.load(
        session, branch_id=s.branch_id, staff=[s], start=start, end=end,
        tz_name=tz_name, with_punches=False,
    )
    tz = get_tz(tz_name)
    out: dict[date, str] = {}
    d = start
    while d <= end:
        fl = ctx.first_lecture(s, d)
        if fl is not None:
            out[d] = fl.scheduled_start.astimezone(tz).strftime("%H:%M")
        d += timedelta(days=1)
    return out


def _row(day: date, regular: str | None, setting: StaffFirstLectureSetting | None,
         *, today: date, now_hhmm: str) -> dict:
    effective = setting.first_lecture_time if setting else regular
    locked = day < today or (
        day == today and effective is not None and effective <= now_hhmm)
    return {
        "date": day.isoformat(),
        "regular_time": regular,
        "set_time": setting.first_lecture_time if setting else None,
        "effective_time": effective,
        "reason": setting.reason if setting else None,
        "set_at": setting.set_at.isoformat() if setting and setting.set_at else None,
        "can_change": not locked,
    }


async def _now(session: AsyncSession, branch_id: uuid.UUID) -> tuple[str, datetime]:
    tz_name = await daily_service.branch_timezone(session, branch_id)
    return tz_name, datetime.now(timezone.utc).astimezone(get_tz(tz_name))


async def _check_window(
    session: AsyncSession, s: Staff, day: date, tz_name: str, now: datetime,
) -> tuple[str | None, StaffFirstLectureSetting | None]:
    """Raise if ``day`` can't be changed; return (regular time, live setting)."""
    today = now.date()
    if day < today:
        raise HTTPException(status_code=422, detail="That day is over.")
    if day > today + timedelta(days=MAX_DAYS_AHEAD):
        raise HTTPException(
            status_code=422, detail=f"You can set it at most {MAX_DAYS_AHEAD} days ahead.")
    regular = (await _regular_times(session, s, day, day, tz_name)).get(day)
    current = await _setting(session, s.id, day)
    effective = current.first_lecture_time if current else regular
    if day == today and effective is not None and effective <= now.strftime("%H:%M"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(f"Today's first lecture time ({admin_notify.fmt_time_12h(effective)}) "
                    "has already passed, so it can no longer be changed for today."),
        )
    return regular, current


async def _rejudge(session: AsyncSession, s: Staff, day: date) -> None:
    """Re-evaluate an already-punched day so the fine follows the new time."""
    await policy.recalculate(
        session, branch_id=s.branch_id, start=day, end=day, staff_ids=[s.id])


async def set_time(
    session: AsyncSession, *, staff_id: uuid.UUID, user_id: uuid.UUID, day: date,
    first_lecture_time: str, reason: str | None = None, ip: str | None = None,
) -> dict:
    s = await leave_service._staff(session, staff_id)
    _teacher(s)
    hm = parse_hhmm(first_lecture_time)
    if hm is None:
        raise HTTPException(status_code=422, detail="Enter a valid first lecture time.")
    hhmm = f"{hm[0]:02d}:{hm[1]:02d}"
    reason = (reason or "").strip() or None
    if reason and len(reason) > REASON_MAX:
        raise HTTPException(
            status_code=422, detail=f"Reason must be at most {REASON_MAX} characters.")

    tz_name, now = await _now(session, s.branch_id)
    today = now.date()
    regular, current = await _check_window(session, s, day, tz_name, now)
    if day == today and hhmm <= now.strftime("%H:%M"):
        raise HTTPException(
            status_code=422, detail="Pick a time later than now for today.")

    old = None
    if current is not None:
        old = {"first_lecture_time": current.first_lecture_time, "reason": current.reason}
        current.first_lecture_time = hhmm
        current.reason = reason
        current.regular_time = regular
        current.set_at = datetime.now(timezone.utc)
        current.updated_by = user_id
        item, action = current, "UPDATE"
    else:
        item = StaffFirstLectureSetting(
            branch_id=s.branch_id, staff_id=s.id, lecture_date=day,
            first_lecture_time=hhmm, regular_time=regular, reason=reason,
            set_at=datetime.now(timezone.utc), created_by=user_id,
        )
        session.add(item)
        action = "CREATE"
    await session.flush()
    await _rejudge(session, s, day)

    await audit_service.log_action(
        session, user_id=user_id, action=action, table_name="staff_first_lecture_settings",
        record_id=item.id, old_values=old,
        new_values={"date": day.isoformat(), "first_lecture_time": hhmm,
                    "regular_time": regular, "reason": reason},
        ip_address=ip, branch_id=s.branch_id,
    )
    when = admin_notify.fmt_day(day, today)
    regular_txt = (f" (regular {admin_notify.fmt_time_12h(regular)})" if regular else "")
    await admin_notify.notify_admins(
        session, branch_id=s.branch_id, record_type=admin_notify.RECORD_FIRST_LECTURE,
        record_id=item.id, actor_user_id=user_id,
        message=(f"Teacher {_name(s)} set the first lecture time {when} to "
                 f"{admin_notify.fmt_time_12h(hhmm)}{regular_txt}."
                 + (f" Reason: {reason}" if reason else "")),
    )
    return _row(day, regular, item, today=today, now_hhmm=now.strftime("%H:%M"))


async def clear(
    session: AsyncSession, *, staff_id: uuid.UUID, user_id: uuid.UUID, day: date,
    ip: str | None = None,
) -> dict:
    s = await leave_service._staff(session, staff_id)
    _teacher(s)
    tz_name, now = await _now(session, s.branch_id)
    regular, current = await _check_window(session, s, day, tz_name, now)
    if current is None:
        raise HTTPException(status_code=404, detail="No first lecture time is set for that day.")
    current.is_deleted = True
    current.updated_by = user_id
    await session.flush()
    await _rejudge(session, s, day)
    await audit_service.log_action(
        session, user_id=user_id, action="DELETE", table_name="staff_first_lecture_settings",
        record_id=current.id, new_values={"cleared": True}, ip_address=ip,
        branch_id=s.branch_id,
    )
    await admin_notify.notify_admins(
        session, branch_id=s.branch_id, record_type=admin_notify.RECORD_FIRST_LECTURE,
        record_id=current.id, actor_user_id=user_id,
        message=(f"Teacher {_name(s)} removed the first lecture time set "
                 f"{admin_notify.fmt_day(day, now.date())}; the timetable applies again."),
    )
    return _row(day, regular, None, today=now.date(), now_hhmm=now.strftime("%H:%M"))


async def my_days(session: AsyncSession, *, staff_id: uuid.UUID, days: int = 7) -> dict:
    """Today + the next ``days`` days (regular vs set time) and the times set in
    the last ``HISTORY_DAYS`` days."""
    s = await leave_service._staff(session, staff_id)
    _teacher(s)
    tz_name, now = await _now(session, s.branch_id)
    today = now.date()
    days = max(1, min(days, MAX_DAYS_AHEAD))
    lo, hi = today - timedelta(days=HISTORY_DAYS), today + timedelta(days=MAX_DAYS_AHEAD)
    settings = {
        r.lecture_date: r for r in (await session.execute(
            select(StaffFirstLectureSetting).where(
                StaffFirstLectureSetting.staff_id == s.id,
                StaffFirstLectureSetting.lecture_date >= lo,
                StaffFirstLectureSetting.lecture_date <= hi,
                StaffFirstLectureSetting.is_deleted == False,  # noqa: E712
            )
        )).scalars()
    }
    regular = await _regular_times(session, s, lo, hi, tz_name)
    now_hhmm = now.strftime("%H:%M")
    upcoming_days = sorted(
        {today + timedelta(days=i) for i in range(days + 1)}
        | {d for d in settings if d >= today})
    upcoming = [_row(d, regular.get(d), settings.get(d), today=today, now_hhmm=now_hhmm)
                for d in upcoming_days]
    past = [_row(d, regular.get(d), settings[d], today=today, now_hhmm=now_hhmm)
            for d in sorted((d for d in settings if d < today), reverse=True)]
    return {"today": today.isoformat(), "upcoming": upcoming, "past": past}
