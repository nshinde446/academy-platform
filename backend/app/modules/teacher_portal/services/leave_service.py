"""Staff leave — apply + balance + history (Teacher Portal Changes 2/3/4,
extended to every department in migration 0082).

Any staff member with a portal login (teaching or non-teaching: office,
housekeeping, security, …) applies for typed leave (casual/sick/paid/lwp); the
request starts ``pending`` and is approved or rejected from Leave Requests. The
leave is keyed by the session's own ``staff_id``, so a person can only ever
file/cancel their own leave. For teachers the row also carries
``teacher_id`` (``staff.linked_teacher_id``) so an approved leave blocks their
lectures in scheduling. Balance per type = Quota − Used(approved) − Pending
(LWP unlimited); quotas are branch-wide, the same for every department.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.services import audit_service
from app.modules.lectures.models.lecture_models import Holiday
from app.modules.staff.models.staff_models import Department, Staff
from app.modules.teacher.models.teacher_models import (
    LeaveTypeQuota,
    TeacherLeave,
)
from app.modules.teacher.repositories import teacher_repository
from app.modules.teacher_portal.services import config_service

# "wof" = WOF/LEAVE (DOC-20261212 §2): taking a weekly off as leave. It has no
# yearly quota — it is limited by the month's WOF allowance (Total − Required
# days from Payroll Month Setup, see attendance.staff_wof_service), shown on the
# balance screen as "WOF left this month".
LEAVE_TYPES = ("casual", "sick", "paid", "lwp", "wof")
QUOTA_TYPES = ("casual", "sick", "paid")  # lwp and wof have no yearly quota
LEAVE_LABELS = {"casual": "Casual leave", "sick": "Sick leave", "paid": "Paid leave",
                "lwp": "Leave Without Pay", "wof": "WOF/LEAVE"}
_ACTIVE = ("pending", "approved")  # statuses that hold/consume balance


async def _staff(session: AsyncSession, staff_id: uuid.UUID) -> Staff:
    s = (await session.execute(
        select(Staff).where(Staff.id == staff_id, Staff.is_deleted == False)  # noqa: E712
    )).scalar_one_or_none()
    if s is None:
        raise HTTPException(status_code=404, detail="Staff record not found")
    return s


async def _own_leaves(session: AsyncSession, s: Staff) -> list[TeacherLeave]:
    return await teacher_repository.list_leaves_for_staff(
        session, s.branch_id, s.id, s.linked_teacher_id
    )


def _owns(s: Staff, leave: TeacherLeave) -> bool:
    if leave.staff_id is not None:
        return leave.staff_id == s.id
    return s.linked_teacher_id is not None and leave.teacher_id == s.linked_teacher_id


def _parse_off(raw: str | None) -> set[int]:
    return {int(p) for p in (raw or "").split(",") if p.strip().isdigit()}


def _weekly_off_set_default() -> set[int]:
    from app.core.config.settings import get_settings
    return _parse_off(get_settings().STAFF_WEEKLY_OFF_DAYS)


def _weekly_off_set(staff: Staff) -> set[int]:
    if staff.weekly_off_days is None:
        return _weekly_off_set_default()
    return _parse_off(staff.weekly_off_days)


async def _holidays(session: AsyncSession, branch_id: uuid.UUID, start: date, end: date) -> set[date]:
    return {
        h for (h,) in (await session.execute(
            select(Holiday.holiday_date).where(
                Holiday.branch_id == branch_id,
                Holiday.holiday_date >= start,
                Holiday.holiday_date <= end,
                Holiday.is_deleted == False,  # noqa: E712
            )
        )).all()
    }


def _count_days(start: date, end: date, half_day: bool, weekly_off: set[int], holidays: set[date]) -> float:
    """Leave day count — working days only (weekly offs + holidays excluded);
    a half-day leave is 0.5 (single date)."""
    if half_day:
        return 0.5
    n = 0
    d = start
    while d <= end:
        if d.weekday() not in weekly_off and d not in holidays:
            n += 1
        d += timedelta(days=1)
    return float(n)


def _row(leave: TeacherLeave, days: float | None = None) -> dict:
    return {
        "id": leave.id,
        "leave_type": leave.leave_type,
        "half_day": leave.half_day,
        "start_date": leave.start_date,
        "end_date": leave.end_date,
        "days": days,
        "reason": leave.reason,
        "status": leave.approval_status,
        "applied_on": leave.created_at.isoformat() if leave.created_at else None,
        "decided_at": leave.decided_at.isoformat() if leave.decided_at else None,
        "decision_note": leave.decision_note,
    }


async def apply_leave(
    session: AsyncSession,
    *,
    staff_id: uuid.UUID,
    user_id: uuid.UUID,
    leave_type: str,
    start_date: date,
    end_date: date,
    half_day: bool,
    reason: str | None,
    ip: str | None = None,
) -> dict:
    leave_type = (leave_type or "casual").lower()
    if leave_type not in LEAVE_TYPES:
        raise HTTPException(status_code=422, detail="Unknown leave type.")
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="To date must not be before From date.")
    if half_day and start_date != end_date:
        raise HTTPException(status_code=422, detail="A half-day leave is a single date.")

    cfg = await config_service.get_config(session)
    if half_day and not cfg.get("leave_half_day_allowed", True):
        raise HTTPException(status_code=422, detail="Half-day leave is not allowed.")

    today = date.today()
    backdate = int(cfg.get("leave_backdate_days", 7) or 0)
    if start_date < today - timedelta(days=backdate):
        raise HTTPException(
            status_code=422,
            detail=f"Leave cannot start more than {backdate} days in the past.",
        )
    # Future bound — end of the academic year (approximated; client to confirm).
    if start_date > today + timedelta(days=365):
        raise HTTPException(status_code=422, detail="Leave is too far in the future.")

    s = await _staff(session, staff_id)

    # Overlap only against still-active (pending/approved) requests.
    existing = await _own_leaves(session, s)
    for e in existing:
        if e.approval_status in _ACTIVE and e.start_date <= end_date and e.end_date >= start_date:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You already have a leave request overlapping these dates.",
            )

    weekly_off = _weekly_off_set(s)
    holidays = await _holidays(session, s.branch_id, start_date, end_date)
    days = _count_days(start_date, end_date, half_day, weekly_off, holidays)
    if days <= 0:
        raise HTTPException(status_code=422, detail="No working days in the selected range.")

    # Quota check for paid types (Q4 default: block, suggest LWP).
    if leave_type in QUOTA_TYPES:
        bal = await _type_balance(session, s, leave_type, start_date.year)
        if bal["available"] is not None and days > bal["available"]:
            raise HTTPException(
                status_code=422,
                detail=(f"Not enough {leave_type} balance "
                        f"({bal['available']:g} left). Apply Leave Without Pay instead."),
            )
    # WOF/LEAVE inside the running month can't exceed the leave balance left
    # (carry-forward included, DOC-20261221 §1); other months are checked when
    # they come round.
    if leave_type == "wof":
        wm = await _wof_month(session, s)
        if wm["left"] is not None and (start_date.year, start_date.month) == (wm["year"], wm["month"]):
            if days > wm["left"]:
                left = max(0.0, wm["left"])
                raise HTTPException(
                    status_code=422,
                    detail=(f"Only {left:g} WOF left in your leave balance. "
                            "Apply another leave type for the rest."),
                )

    leave = await teacher_repository.create_leave(
        session, staff_id=s.id, teacher_id=s.linked_teacher_id, branch_id=s.branch_id,
        start_date=start_date, end_date=end_date, reason=reason,
        approval_status="pending", requested_by=user_id,
        leave_type=leave_type, half_day=half_day,
    )
    await audit_service.log_action(
        session, user_id=user_id, action="CREATE", table_name="teacher_leaves",
        record_id=leave.id,
        new_values={"leave_request": True, "type": leave_type, "days": days, "status": "pending"},
        ip_address=ip, branch_id=s.branch_id,
    )
    from app.modules.teacher_portal.services import admin_notify

    await admin_notify.notify_admins(
        session, branch_id=s.branch_id, record_type=admin_notify.RECORD_LEAVE,
        record_id=leave.id, actor_user_id=user_id,
        message=(f"Staff {_staff_name(s)} has applied for "
                 f"{LEAVE_LABELS.get(leave_type, leave_type + ' leave')}: "
                 f"{_span(start_date, end_date, half_day)} (awaiting approval)."),
    )
    return _row(leave, days)


def _staff_name(s: Staff) -> str:
    return f"{s.first_name} {s.last_name}".strip()


def _span(start: date, end: date, half_day: bool = False) -> str:
    def f(d: date) -> str:
        return f"{d.day} {d.strftime('%b')}"
    if start == end:
        return f(start) + (" (half day)" if half_day else "")
    return f"{f(start)} – {f(end)}"


async def _leaves_for_year(
    session: AsyncSession, staff: Staff, year: int
) -> list[TeacherLeave]:
    return [r for r in await _own_leaves(session, staff) if r.start_date.year == year]


async def _type_balance(
    session: AsyncSession, staff: Staff, leave_type: str, year: int
) -> dict:
    quota = (await session.execute(
        select(LeaveTypeQuota.quota_days).where(
            LeaveTypeQuota.branch_id == staff.branch_id,
            LeaveTypeQuota.year == year,
            LeaveTypeQuota.leave_type == leave_type,
            LeaveTypeQuota.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    quota_val = float(quota) if quota is not None else None

    weekly_off = _weekly_off_set(staff)
    used = pending = 0.0
    for lv in await _leaves_for_year(session, staff, year):
        if lv.leave_type != leave_type or lv.approval_status not in _ACTIVE:
            continue
        hol = await _holidays(session, staff.branch_id, lv.start_date, lv.end_date)
        d = _count_days(lv.start_date, lv.end_date, lv.half_day, weekly_off, hol)
        if lv.approval_status == "approved":
            used += d
        else:
            pending += d

    available = None if quota_val is None else round(quota_val - used - pending, 1)
    return {
        "leave_type": leave_type,
        "quota": quota_val,
        "used": round(used, 1),
        "pending": round(pending, 1),
        "available": available,
    }


async def balance(session: AsyncSession, staff_id: uuid.UUID, year: int) -> dict:
    """Per-type balance cards for the signed-in staff member (Change 3)."""
    s = await _staff(session, staff_id)
    return {
        "year": year,
        "types": [await _type_balance(session, s, lt, year) for lt in LEAVE_TYPES],
        "wof_month": await _wof_month(session, s),
    }


async def _wof_month(session: AsyncSession, s: Staff) -> dict:
    """The Leave Summary for the WOF/LEAVE card (DOC-20261221 §1.4):
    Carry-Forward + Current Month Leave (+ Holidays Worked) = Total Available,
    − Leave Taken = Remaining. ``planned`` = pending/approved WOF/LEAVE days
    still ahead this month; ``left`` = Remaining − planned, the most WOF/LEAVE
    that can still be applied for this month (None when there is no balance)."""
    from app.modules.attendance.services import staff_wof_service
    from app.modules.teacher_portal.services import wof_service

    today = await staff_wof_service._today(session, s.branch_id)
    bal = await wof_service.balance(session, s, today=today)
    planned = 0.0
    month_end = date(today.year + (today.month == 12), today.month % 12 + 1, 1) - timedelta(days=1)
    for lv in await _own_leaves(session, s):
        if lv.leave_type != "wof" or lv.approval_status not in _ACTIVE:
            continue
        lo, hi = max(lv.start_date, today), min(lv.end_date, month_end)
        if lo <= hi:
            planned += 0.5 if lv.half_day else float((hi - lo).days + 1)
    keys = ("set_up", "required_days", "carry_forward", "current_month", "worked_off_days",
            "total_available", "taken", "remaining")
    out = {"year": today.year, "month": today.month, "planned": planned}
    out.update({k: (bal[k] if bal else None) for k in keys})
    out["set_up"] = bool(bal and bal["set_up"])
    out["left"] = None if bal is None else round(bal["remaining"] - planned, 1)
    return out


async def my_leaves(
    session: AsyncSession,
    staff_id: uuid.UUID,
    *,
    year: int | None = None,
    month: int | None = None,
    status_filter: str | None = None,
) -> list[dict]:
    """My requests, newest first, with filters (Change 4)."""
    s = await _staff(session, staff_id)
    rows = await _own_leaves(session, s)
    weekly_off = _weekly_off_set(s)
    out: list[dict] = []
    for r in sorted(rows, key=lambda x: (x.created_at or datetime.min.replace(tzinfo=timezone.utc)), reverse=True):
        if year is not None and r.start_date.year != year:
            continue
        if month is not None and r.start_date.month != month:
            continue
        if status_filter and r.approval_status != status_filter:
            continue
        hol = await _holidays(session, s.branch_id, r.start_date, r.end_date)
        out.append(_row(r, _count_days(r.start_date, r.end_date, r.half_day, weekly_off, hol)))
    return out


async def cancel_leave(
    session: AsyncSession, *, staff_id: uuid.UUID, leave_id: uuid.UUID, user_id: uuid.UUID,
    ip: str | None = None,
) -> None:
    s = await _staff(session, staff_id)
    leave = await teacher_repository.get_leave_by_id(session, leave_id)
    if leave is None or not _owns(s, leave):
        raise HTTPException(status_code=404, detail="Leave request not found")
    if leave.approval_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only a pending request can be cancelled.",
        )
    # Keep the record in history (not deleted) — mark cancelled.
    leave.approval_status = "cancelled"
    leave.decided_by = user_id
    leave.decided_at = datetime.now(timezone.utc)
    await session.flush()
    await audit_service.log_action(
        session, user_id=user_id, action="UPDATE", table_name="teacher_leaves",
        record_id=leave.id, new_values={"approval_status": "cancelled"}, ip_address=ip,
        branch_id=s.branch_id,
    )


# ── admin: approve / reject ──────────────────────────────────────────────────

async def list_requests(
    session: AsyncSession, *, branch_id: uuid.UUID, status_filter: str | None = None,
) -> list[dict]:
    """Every department's leave requests for the branch, with who asked."""
    rows = await teacher_repository.list_leaves(session, branch_id, status=status_filter)
    staff_rows = (await session.execute(
        select(Staff, Department.name)
        .outerjoin(Department, Department.id == Staff.department_id)
        .where(Staff.branch_id == branch_id)
    )).all()
    by_id = {st.id: (st, dept) for st, dept in staff_rows}
    by_teacher = {st.linked_teacher_id: (st, dept) for st, dept in staff_rows
                  if st.linked_teacher_id is not None and not st.is_deleted}
    out: list[dict] = []
    for r in rows:
        hit = by_id.get(r.staff_id) if r.staff_id else by_teacher.get(r.teacher_id)
        if hit is not None:
            st, dept = hit
            name, code = f"{st.first_name} {st.last_name}".strip(), st.emp_code
            weekly_off = _weekly_off_set(st)
        else:
            t = await teacher_repository.get_by_id(session, r.teacher_id) if r.teacher_id else None
            name = f"{t.first_name} {t.last_name}".strip() if t else "—"
            code, dept, weekly_off = None, None, _weekly_off_set_default()
        hol = await _holidays(session, branch_id, r.start_date, r.end_date)
        days = _count_days(r.start_date, r.end_date, r.half_day, weekly_off, hol)
        out.append({
            **_row(r, days), "staff_id": r.staff_id, "teacher_id": r.teacher_id,
            "name": name, "teacher_name": name, "employee_code": code, "department": dept,
        })
    out.sort(key=lambda x: x["start_date"], reverse=True)
    return out


async def decide(
    session: AsyncSession, *, leave_id: uuid.UUID, approve: bool, actor_id: uuid.UUID,
    branch_id: uuid.UUID, note: str | None = None, ip: str | None = None,
) -> dict:
    leave = await teacher_repository.get_leave_by_id(session, leave_id)
    if leave is None or leave.branch_id != branch_id:
        raise HTTPException(status_code=404, detail="Leave request not found")
    if leave.approval_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This request is already {leave.approval_status}.",
        )
    leave.approval_status = "approved" if approve else "rejected"
    leave.decided_by = actor_id
    leave.decided_at = datetime.now(timezone.utc)
    leave.decision_note = note
    await session.flush()
    await audit_service.log_action(
        session, user_id=actor_id, action="UPDATE", table_name="teacher_leaves",
        record_id=leave.id, new_values={"approval_status": leave.approval_status}, ip_address=ip,
        branch_id=branch_id,
    )
    if approve:
        await _notify_on_leave(session, leave, actor_id)
    return _row(leave)


async def _notify_on_leave(session: AsyncSession, leave: TeacherLeave, actor_id: uuid.UUID) -> None:
    """Spec §3: "Staff [Name] is on Leave" to the other admins once approved."""
    from app.modules.teacher_portal.services import admin_notify

    st = None
    if leave.staff_id is not None:
        st = (await session.execute(select(Staff).where(Staff.id == leave.staff_id))).scalar_one_or_none()
    elif leave.teacher_id is not None:
        st = (await session.execute(select(Staff).where(
            Staff.linked_teacher_id == leave.teacher_id, Staff.is_deleted == False,  # noqa: E712
        ))).scalars().first()
    if st is None:
        return
    await admin_notify.notify_admins(
        session, branch_id=leave.branch_id, record_type=admin_notify.RECORD_LEAVE,
        record_id=leave.id, actor_user_id=actor_id, skip_user_id=actor_id,
        message=(f"Staff {_staff_name(st)} is on Leave: "
                 f"{_span(leave.start_date, leave.end_date, leave.half_day)}."),
    )
