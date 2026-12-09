"""Prior intimation of late arrival (Staff Prior Intimation & Late Fine spec §2–3).

A staff member (any department) tells the admin in advance that they will be
late on a day: expected arrival time + a required reason. The admins get an
in-app notification and see it under "Upcoming Leaves & Late Arrivals".

The notice never cancels a fine (spec §4). It is shown against that day in the
late-fine review, where HR keeps or waives the fine
(``attendance/services/staff_fine_review_service``).

Rules (defaults taken for the spec's open questions):
- Only today or a future date, up to ``MAX_DAYS_AHEAD`` ahead.
- For today: only before punching in, and the expected time must still be ahead.
- One notice per person per day; submitting again updates it.
- It can be cancelled until the staff member punches in that day.
- Not on a day already covered by a pending/approved full-day leave.
Submitting after the shift / first-lecture start is allowed but flagged to HR.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import (
    StaffDailyAttendance,
    StaffLateIntimation,
)
from app.modules.attendance.services import daily_service
from app.modules.attendance.time_utils import get_tz, parse_hhmm
from app.modules.audit.services import audit_service
from app.modules.staff.models.staff_models import Department, Staff
from app.modules.teacher_portal.services import admin_notify, leave_service

MAX_DAYS_AHEAD = 30
REASON_MIN, REASON_MAX = 3, 300
UPCOMING_DAYS = 14


def _name(s: Staff) -> str:
    return f"{s.first_name} {s.last_name}".strip()


async def _now_local(session: AsyncSession, branch_id: uuid.UUID) -> datetime:
    tz = get_tz(await daily_service.branch_timezone(session, branch_id))
    return datetime.now(timezone.utc).astimezone(tz)


async def _day_row(
    session: AsyncSession, s: Staff, day: date
) -> StaffDailyAttendance | None:
    return (await session.execute(
        select(StaffDailyAttendance).where(
            StaffDailyAttendance.staff_id == s.id,
            StaffDailyAttendance.branch_id == s.branch_id,
            StaffDailyAttendance.attendance_date == day,
            StaffDailyAttendance.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()


async def _live(
    session: AsyncSession, staff_id: uuid.UUID, day: date
) -> StaffLateIntimation | None:
    return (await session.execute(
        select(StaffLateIntimation).where(
            StaffLateIntimation.staff_id == staff_id,
            StaffLateIntimation.intimation_date == day,
            StaffLateIntimation.is_deleted == False,  # noqa: E712
        )
    )).scalars().first()


def _row(i: StaffLateIntimation, *, punched_in: bool = False, decision: str | None = None,
         decision_note: str | None = None, today: date | None = None) -> dict:
    return {
        "id": i.id,
        "date": i.intimation_date.isoformat(),
        "expected_arrival": i.expected_arrival,
        "reason": i.reason,
        "submitted_at": i.submitted_at.isoformat() if i.submitted_at else None,
        "can_cancel": (not punched_in) and (today is None or i.intimation_date >= today),
        "fine_decision": decision,
        "fine_decision_note": decision_note,
    }


async def submit(
    session: AsyncSession,
    *,
    staff_id: uuid.UUID,
    user_id: uuid.UUID,
    day: date,
    expected_arrival: str,
    reason: str,
    ip: str | None = None,
) -> dict:
    reason = (reason or "").strip()
    if len(reason) < REASON_MIN:
        raise HTTPException(status_code=422, detail="Please enter a reason / remark.")
    if len(reason) > REASON_MAX:
        raise HTTPException(status_code=422, detail=f"Reason must be at most {REASON_MAX} characters.")
    hm = parse_hhmm(expected_arrival)
    if hm is None:
        raise HTTPException(status_code=422, detail="Enter a valid expected arrival time.")
    hhmm = f"{hm[0]:02d}:{hm[1]:02d}"

    s = await leave_service._staff(session, staff_id)
    now = await _now_local(session, s.branch_id)
    today = now.date()
    if day < today:
        raise HTTPException(status_code=422, detail="You can only inform for today or a future date.")
    if day > today + timedelta(days=MAX_DAYS_AHEAD):
        raise HTTPException(
            status_code=422, detail=f"You can inform at most {MAX_DAYS_AHEAD} days ahead.")

    if day == today:
        row = await _day_row(session, s, day)
        if row is not None and row.first_in is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You have already punched in today.",
            )
        if hhmm <= now.strftime("%H:%M"):
            raise HTTPException(
                status_code=422, detail="The expected arrival time has already passed.")

    for lv in await leave_service._own_leaves(session, s):
        if (lv.approval_status in ("pending", "approved") and not lv.half_day
                and lv.start_date <= day <= lv.end_date):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You have a leave request for this date.",
            )

    existing = await _live(session, s.id, day)
    submitted_at = datetime.now(timezone.utc)
    if existing is not None:
        old = {"expected_arrival": existing.expected_arrival, "reason": existing.reason}
        existing.expected_arrival = hhmm
        existing.reason = reason
        existing.submitted_at = submitted_at
        existing.updated_by = user_id
        item, action = existing, "UPDATE"
    else:
        old = None
        item = StaffLateIntimation(
            branch_id=s.branch_id, staff_id=s.id, intimation_date=day,
            expected_arrival=hhmm, reason=reason, submitted_at=submitted_at,
            created_by=user_id,
        )
        session.add(item)
        action = "CREATE"
    await session.flush()

    await audit_service.log_action(
        session, user_id=user_id, action=action, table_name="staff_late_intimations",
        record_id=item.id, old_values=old,
        new_values={"date": day.isoformat(), "expected_arrival": hhmm, "reason": reason},
        ip_address=ip, branch_id=s.branch_id,
    )

    when = admin_notify.fmt_day(day, today)
    verb = "is arriving late" if day == today else "will arrive late"
    updated = " (updated)" if action == "UPDATE" else ""
    await admin_notify.notify_admins(
        session, branch_id=s.branch_id, record_type=admin_notify.RECORD_LATE_ARRIVAL,
        record_id=item.id, actor_user_id=user_id,
        message=(f"Staff {_name(s)} {verb} {when} at "
                 f"{admin_notify.fmt_time_12h(hhmm)}{updated}. Reason: {reason}"),
    )
    return _row(item, today=today)


async def cancel(
    session: AsyncSession, *, staff_id: uuid.UUID, user_id: uuid.UUID,
    intimation_id: uuid.UUID, ip: str | None = None,
) -> None:
    s = await leave_service._staff(session, staff_id)
    item = (await session.execute(
        select(StaffLateIntimation).where(
            StaffLateIntimation.id == intimation_id,
            StaffLateIntimation.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    if item is None or item.staff_id != s.id:
        raise HTTPException(status_code=404, detail="Late arrival notice not found")
    today = (await _now_local(session, s.branch_id)).date()
    row = await _day_row(session, s, item.intimation_date)
    if item.intimation_date < today or (row is not None and row.first_in is not None):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This notice can no longer be cancelled — you have already punched in.",
        )
    item.is_deleted = True
    item.updated_by = user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=user_id, action="DELETE", table_name="staff_late_intimations",
        record_id=item.id, new_values={"cancelled": True}, ip_address=ip, branch_id=s.branch_id,
    )
    when = admin_notify.fmt_day(item.intimation_date, today)
    await admin_notify.notify_admins(
        session, branch_id=s.branch_id, record_type=admin_notify.RECORD_LATE_ARRIVAL,
        record_id=item.id, actor_user_id=user_id,
        message=f"Staff {_name(s)} cancelled their late arrival notice for {when.removeprefix('on ')}.",
    )


async def my_list(session: AsyncSession, *, staff_id: uuid.UUID, past_days: int = 60) -> dict:
    """The staff member's own notices: upcoming, and the recent past with HR's
    decision on that day's fine (spec point 3 — staff can see the decision)."""
    s = await leave_service._staff(session, staff_id)
    today = (await _now_local(session, s.branch_id)).date()
    items = list((await session.execute(
        select(StaffLateIntimation).where(
            StaffLateIntimation.staff_id == s.id,
            StaffLateIntimation.is_deleted == False,  # noqa: E712
            StaffLateIntimation.intimation_date >= today - timedelta(days=past_days),
        ).order_by(StaffLateIntimation.intimation_date.desc())
    )).scalars().all())
    days = {
        r.attendance_date: r for r in (await session.execute(
            select(StaffDailyAttendance).where(
                StaffDailyAttendance.staff_id == s.id,
                StaffDailyAttendance.attendance_date.in_([i.intimation_date for i in items]),
                StaffDailyAttendance.is_deleted == False,  # noqa: E712
            )
        )).scalars()
    } if items else {}
    upcoming, past = [], []
    for i in items:
        r = days.get(i.intimation_date)
        punched = r is not None and r.first_in is not None
        out = _row(
            i, punched_in=punched, today=today,
            decision=(r.fine_decision if r is not None else None),
            decision_note=(r.fine_decision_note if r is not None else None),
        )
        (upcoming if i.intimation_date >= today and not punched else past).append(out)
    upcoming.reverse()  # soonest first
    return {"today": today.isoformat(), "upcoming": upcoming, "past": past}


async def upcoming_for_admin(
    session: AsyncSession, *, branch_id: uuid.UUID, days: int = UPCOMING_DAYS,
) -> dict:
    """Admin dashboard "Upcoming Leaves & Late Arrivals" (spec §3): live late
    arrival notices and pending/approved leave from today for ``days`` days."""
    days = max(1, min(days, 60))
    now = await _now_local(session, branch_id)
    today = now.date()
    horizon = today + timedelta(days=days)

    rows = (await session.execute(
        select(StaffLateIntimation, Staff, Department.name)
        .join(Staff, Staff.id == StaffLateIntimation.staff_id)
        .outerjoin(Department, Department.id == Staff.department_id)
        .where(
            StaffLateIntimation.branch_id == branch_id,
            StaffLateIntimation.is_deleted == False,  # noqa: E712
            StaffLateIntimation.intimation_date >= today,
            StaffLateIntimation.intimation_date <= horizon,
        )
        .order_by(StaffLateIntimation.intimation_date, StaffLateIntimation.expected_arrival)
    )).all()
    punched = set()
    if rows:
        punched = {
            (r.staff_id, r.attendance_date) for r in (await session.execute(
                select(StaffDailyAttendance).where(
                    StaffDailyAttendance.branch_id == branch_id,
                    StaffDailyAttendance.attendance_date == today,
                    StaffDailyAttendance.first_in.isnot(None),
                    StaffDailyAttendance.is_deleted == False,  # noqa: E712
                )
            )).scalars()
        }
    late = [
        {
            "id": i.id, "staff_id": st.id, "name": _name(st), "employee_code": st.emp_code,
            "department": dept, "date": i.intimation_date.isoformat(),
            "expected_arrival": i.expected_arrival, "reason": i.reason,
            "submitted_at": i.submitted_at.isoformat() if i.submitted_at else None,
            "arrived": (st.id, i.intimation_date) in punched,
        }
        for i, st, dept in rows
    ]

    leaves = [
        {
            "id": lv["id"], "staff_id": lv["staff_id"], "name": lv["name"],
            "employee_code": lv["employee_code"], "department": lv["department"],
            "leave_type": lv["leave_type"], "half_day": lv["half_day"],
            "start_date": lv["start_date"].isoformat(), "end_date": lv["end_date"].isoformat(),
            "days": lv["days"], "status": lv["status"], "reason": lv["reason"],
        }
        for lv in await leave_service.list_requests(session, branch_id=branch_id)
        if lv["status"] in ("pending", "approved")
        and lv["end_date"] >= today and lv["start_date"] <= horizon
    ]
    leaves.sort(key=lambda x: (x["start_date"], x["name"]))
    return {"today": today.isoformat(), "until": horizon.isoformat(),
            "late_arrivals": late, "leaves": leaves}
