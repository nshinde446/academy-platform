"""HR late-fine review (Staff Prior Intimation & Late Fine spec §4).

A late day is fined by the normal rules. Here HR / Admin sees each fined day,
with the staff member's prior intimation (reason, expected time) when there was
one, and decides per day: KEEP (deduct) or WAIVE. The decision lives on the
day row (``staff_daily_attendance.fine_decision``); the original fine stays in
``fine_amount``, and ``staff_policy_service.day_figures`` applies the waiver for
every reader, payroll included.

Defaults taken for the spec's open questions:
1. No hard deadline for informing; a notice sent after that day's reference
   time (shift / first lecture start) is flagged "Informed after start".
2. HR may add a short note with either decision (optional).
3. The staff member sees the decision in their portal, and is notified.
4. Arriving later than the time they gave is flagged "Later than informed".
Decisions are locked once that month's payroll is closed.

DOC-20261212 §4: a reason may now be given any time during the day, also after
arriving; such a reason is flagged "Informed after arrival".
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import (
    StaffDailyAttendance,
    StaffLateIntimation,
)
from app.modules.attendance.services import daily_service
from app.modules.attendance.services import staff_policy_service as policy
from app.modules.attendance.time_utils import get_tz, parse_hhmm
from app.modules.audit.services import audit_service
from app.modules.auth.models.auth_models import User
from app.modules.staff.models.staff_models import Department, Staff

MAX_RANGE_DAYS = 62
NOTE_MAX = 300
DECISIONS = (policy.FINE_KEEP, policy.FINE_WAIVE)


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _minutes(hhmm: str | None) -> int | None:
    hm = parse_hhmm(hhmm)
    return None if hm is None else hm[0] * 60 + hm[1]


def intimation_flags(
    intimation: StaffLateIntimation | None, *, day: date, in_local: datetime | None,
    reference_hhmm: str | None, tz,
) -> dict:
    """``informed_after_start`` / ``arrived_after_expected`` /
    ``informed_after_arrival`` for one day."""
    out = {"informed_after_start": False, "arrived_after_expected": False,
           "informed_after_arrival": False}
    if intimation is None:
        return out
    sub_at = _utc(intimation.submitted_at)
    if sub_at is not None and in_local is not None and sub_at > in_local:
        # Told after already punching in: the reason explains the delay, the
        # time they gave is not a forecast, so "Later than informed" is moot.
        out["informed_after_arrival"] = True
    ref = _minutes(reference_hhmm)
    sub = _utc(intimation.submitted_at)
    if ref is not None and sub is not None:
        sub_local = sub.astimezone(tz)
        out["informed_after_start"] = (
            sub_local.date() > day
            or (sub_local.date() == day and sub_local.hour * 60 + sub_local.minute > ref)
        )
    exp = _minutes(intimation.expected_arrival)
    if exp is not None and in_local is not None and not out["informed_after_arrival"]:
        out["arrived_after_expected"] = in_local.hour * 60 + in_local.minute > exp
    return out


async def intimations_by_day(
    session: AsyncSession, *, branch_id: uuid.UUID, start: date, end: date,
    staff_id: uuid.UUID | None = None, kind: str = "LATE_ARRIVAL",
) -> dict[tuple[uuid.UUID, date], StaffLateIntimation]:
    q = select(StaffLateIntimation).where(
        StaffLateIntimation.branch_id == branch_id,
        StaffLateIntimation.kind == kind,
        StaffLateIntimation.is_deleted == False,  # noqa: E712
        StaffLateIntimation.intimation_date >= start,
        StaffLateIntimation.intimation_date <= end,
    )
    if staff_id is not None:
        q = q.where(StaffLateIntimation.staff_id == staff_id)
    return {
        (i.staff_id, i.intimation_date): i
        for i in (await session.execute(q)).scalars()
    }


async def list_fined_days(
    session: AsyncSession, *, branch_id: uuid.UUID, start: date, end: date,
    only_intimated: bool = False, decision: str | None = None,
) -> dict:
    """Every fined day in [start, end] across the branch, newest first."""
    if start > end:
        raise HTTPException(status_code=422, detail="From date must not be after To date")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise HTTPException(status_code=422, detail=f"Pick at most {MAX_RANGE_DAYS} days.")

    tz_name = await daily_service.branch_timezone(session, branch_id)
    tz = get_tz(tz_name)
    slabs = await policy.load_slabs(session)
    rows = (await session.execute(
        select(StaffDailyAttendance, Staff, Department.name)
        .join(Staff, Staff.id == StaffDailyAttendance.staff_id)
        .outerjoin(Department, Department.id == Staff.department_id)
        .where(
            StaffDailyAttendance.branch_id == branch_id,
            StaffDailyAttendance.attendance_date >= start,
            StaffDailyAttendance.attendance_date <= end,
            StaffDailyAttendance.first_in.isnot(None),
            StaffDailyAttendance.is_deleted == False,  # noqa: E712
        )
    )).all()
    intim = await intimations_by_day(session, branch_id=branch_id, start=start, end=end)
    decider_ids = {r.fine_decided_by for r, _, _ in rows if r.fine_decided_by}
    deciders = {
        u.id: f"{u.first_name} {u.last_name}".strip()
        for u in (await session.execute(
            select(User).where(User.id.in_(decider_ids))
        )).scalars()
    } if decider_ids else {}

    out: list[dict] = []
    summary = {"days": 0, "fine_total": 0.0, "waived_total": 0.0, "to_review": 0,
               "with_intimation": 0}
    for r, st, dept in rows:
        fig = policy.day_figures(r, st, tz_name, slabs)
        if fig["fine_raw"] <= 0:
            continue
        i = intim.get((st.id, r.attendance_date))
        if only_intimated and i is None:
            continue
        if decision == "PENDING" and fig["fine_decision"] is not None:
            continue
        if decision in DECISIONS and fig["fine_decision"] != decision:
            continue
        in_local = _utc(r.first_in).astimezone(tz)
        flags = intimation_flags(
            i, day=r.attendance_date, in_local=in_local,
            reference_hhmm=fig["reference"], tz=tz,
        )
        out.append({
            "day_id": r.id,
            "date": r.attendance_date.isoformat(),
            "staff_id": st.id,
            "name": f"{st.first_name} {st.last_name}".strip(),
            "employee_code": st.emp_code,
            "department": dept,
            "reference": fig["reference"],
            "reference_kind": fig["reference_kind"],
            "in": in_local.strftime("%H:%M"),
            "late_minutes": fig["late_minutes"],
            "fine": fig["fine_raw"],
            "fine_after_decision": fig["fine"],
            "decision": fig["fine_decision"],
            "decision_note": r.fine_decision_note if fig["fine_decision"] else None,
            "decided_by": deciders.get(r.fine_decided_by) if fig["fine_decision"] else None,
            "decided_at": (_utc(r.fine_decided_at).isoformat()
                           if fig["fine_decision"] and r.fine_decided_at else None),
            "intimation": None if i is None else {
                "expected_arrival": i.expected_arrival,
                "reason": i.reason,
                "submitted_at": _utc(i.submitted_at).isoformat() if i.submitted_at else None,
                **flags,
            },
        })
        summary["days"] += 1
        summary["fine_total"] += fig["fine"]
        if fig["waived"]:
            summary["waived_total"] += fig["fine_raw"]
        if fig["fine_decision"] is None:
            summary["to_review"] += 1
        if i is not None:
            summary["with_intimation"] += 1
    out.sort(key=lambda x: x["name"])
    out.sort(key=lambda x: x["date"], reverse=True)  # stable: newest day, then A–Z
    summary["fine_total"] = round(summary["fine_total"], 2)
    summary["waived_total"] = round(summary["waived_total"], 2)
    return {"start": start.isoformat(), "end": end.isoformat(), "rows": out, "summary": summary}


async def _payroll_locked(session: AsyncSession, branch_id: uuid.UUID, day: date) -> bool:
    from app.modules.payroll.models.payroll_models import PayrollMonthSettings

    lifecycle = (await session.execute(
        select(PayrollMonthSettings.lifecycle).where(
            PayrollMonthSettings.branch_id == branch_id,
            PayrollMonthSettings.year == day.year,
            PayrollMonthSettings.month == day.month,
            PayrollMonthSettings.is_deleted == False,  # noqa: E712
        )
    )).scalars().first()
    return lifecycle is not None and lifecycle != "OPEN"


async def decide(
    session: AsyncSession, *, branch_id: uuid.UUID, day_id: uuid.UUID, decision: str,
    note: str | None, actor_id: uuid.UUID, ip: str | None = None,
) -> dict:
    decision = (decision or "").upper()
    if decision not in DECISIONS:
        raise HTTPException(status_code=422, detail="Decision must be KEEP or WAIVE.")
    note = (note or "").strip() or None
    if note and len(note) > NOTE_MAX:
        raise HTTPException(status_code=422, detail=f"Note must be at most {NOTE_MAX} characters.")

    pair = (await session.execute(
        select(StaffDailyAttendance, Staff)
        .join(Staff, Staff.id == StaffDailyAttendance.staff_id)
        .where(
            StaffDailyAttendance.id == day_id,
            StaffDailyAttendance.is_deleted == False,  # noqa: E712
        )
    )).first()
    if pair is None or pair[0].branch_id != branch_id:
        raise HTTPException(status_code=404, detail="Attendance day not found")
    row, st = pair
    tz_name = await daily_service.branch_timezone(session, branch_id)
    fig = policy.day_figures(row, st, tz_name, await policy.load_slabs(session))
    if fig["fine_raw"] <= 0:
        raise HTTPException(status_code=422, detail="There is no fine on this day.")
    if await _payroll_locked(session, branch_id, row.attendance_date):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(f"Payroll for {row.attendance_date.strftime('%B %Y')} is closed. "
                    "Reopen the month in Payroll to change this fine."),
        )

    old = {"fine_decision": row.fine_decision, "note": row.fine_decision_note}
    row.fine_decision = decision
    row.fine_decision_note = note
    row.fine_decided_by = actor_id
    row.fine_decided_at = datetime.now(timezone.utc)
    await session.flush()
    await audit_service.log_action(
        session, user_id=actor_id, action="UPDATE", table_name="staff_daily_attendance",
        record_id=row.id, old_values=old,
        new_values={"fine_decision": decision, "note": note, "fine": fig["fine_raw"],
                    "date": row.attendance_date.isoformat(), "fine_review": True},
        ip_address=ip, branch_id=branch_id,
    )

    from app.modules.teacher_portal.services import admin_notify

    d = row.attendance_date
    when = f"{d.day} {d.strftime('%b')}"
    amount = f"₹{fig['fine_raw']:g}"
    msg = (f"Your late fine of {amount} for {when} has been waived."
           if decision == policy.FINE_WAIVE
           else f"Your late fine of {amount} for {when} has been kept after review.")
    if note:
        msg += f" Note: {note}"
    await admin_notify.notify_staff_login(
        session, branch_id=branch_id, staff_id=st.id,
        record_type=admin_notify.RECORD_FINE_DECISION, record_id=row.id,
        message=msg, actor_user_id=actor_id,
    )
    return {
        "day_id": row.id, "decision": decision, "decision_note": note,
        "fine": fig["fine_raw"], "fine_after_decision": 0.0 if decision == policy.FINE_WAIVE
        else fig["fine_raw"],
    }

