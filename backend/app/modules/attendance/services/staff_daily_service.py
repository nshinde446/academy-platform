"""Staff day-attendance aggregation — the staff twin of ``daily_service``.

Turns ``StaffRawPunchLog`` rows into one ``StaffDailyAttendance`` per staff per
LOCAL day. Differs from the student flow in three ways:

- cutoffs are **shift-based** (per-staff ``shift_start`` / ``shift_end``, falling
  back to ``STAFF_SHIFT_*`` settings) rather than the coaching class-start;
- it derives WORK / OT / BREAK minutes to feed the TeamOffice-style reports;
- an empty day resolves to WO (weekly-off), HOLIDAY, or ABSENT.

Idempotent and MANUAL-safe, exactly like the student rebuild.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import get_settings
from app.modules.attendance.models.attendance_models import (
    StaffDailyAttendance,
    StaffRawPunchLog,
)
from app.modules.attendance.services.daily_service import branch_timezone
from app.modules.attendance.time_utils import (
    day_bounds,
    get_tz,
    local_date_of,
    local_time_on,
)
from app.modules.lectures.models.lecture_models import Holiday
from app.modules.staff.models.staff_models import Staff


def _parse_hhmm(value: str | None, default: str) -> time:
    """Wall-clock time, tolerant of the separator staff shift times are entered
    with — ``08:00``, ``08.00`` (dot), ``8-00``, ``0800`` all parse to 08:00.
    Falls back to ``default`` when ``value`` can't be read."""
    for candidate in (value, default):
        if candidate is None:
            continue
        digits = re.findall(r"\d+", str(candidate))
        if len(digits) >= 2:
            h, m = int(digits[0]), int(digits[1])
        elif len(digits) == 1 and len(digits[0]) in (3, 4):
            d = digits[0].zfill(4)
            h, m = int(d[:2]), int(d[2:])
        else:
            continue
        if 0 <= h < 24 and 0 <= m < 60:
            return time(h, m)
    h, m = default.split(":")  # well-formed constant, last resort
    return time(int(h), int(m))


def _weekly_off_set(value: str | None, default: str) -> set[int]:
    raw = value if value is not None else default
    out: set[int] = set()
    for part in (raw or "").split(","):
        part = part.strip()
        if part.isdigit():
            out.add(int(part))
    return out


async def _get_row(
    session: AsyncSession, staff_id: uuid.UUID, day: date
) -> StaffDailyAttendance | None:
    return (await session.execute(
        select(StaffDailyAttendance).where(
            StaffDailyAttendance.staff_id == staff_id,
            StaffDailyAttendance.attendance_date == day,
            StaffDailyAttendance.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()


async def manual_mark(
    session: AsyncSession,
    *,
    staff_id: uuid.UUID,
    branch_id: uuid.UUID,
    day: date,
    in_time: str,
    out_time: str | None,
    user_id: uuid.UUID,
    reason: str | None = None,
) -> StaffDailyAttendance:
    """Manager enters a staff member's attendance by hand (In Time, optional Out
    Time) when the biometric device didn't capture it (FRS §4.1 / T11). Writes a
    MANUAL row stamped with who made the entry, when, and why (``override_by`` /
    ``override_at`` / ``manual_reason``), then judges it with the same policy
    engine as a punched day — so the fine is recalculated and the day carries
    the Manual Punch flag. A later punch sync won't overwrite a MANUAL row."""
    from fastapi import HTTPException, status as http_status

    from app.modules.attendance.services import staff_policy_service as policy

    staff = (await session.execute(
        select(Staff).where(
            Staff.id == staff_id, Staff.branch_id == branch_id,
            Staff.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    if staff is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="Staff not found")

    tz_name = await branch_timezone(session, branch_id)
    in_t = _parse_hhmm(in_time, "")
    first_in = local_time_on(day, tz_name, in_t.hour, in_t.minute)
    last_out = None
    if out_time:
        out_t = _parse_hhmm(out_time, "")
        last_out = local_time_on(day, tz_name, out_t.hour, out_t.minute)
        if last_out <= first_in:
            raise HTTPException(
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Out time must be after in time",
            )

    now = datetime.now(timezone.utc)
    row = await _get_row(session, staff_id, day)
    if row is None:
        row = StaffDailyAttendance(
            staff_id=staff_id, branch_id=branch_id, attendance_date=day,
        )
        session.add(row)
    row.first_in = first_in
    row.last_out = last_out
    row.source = "MANUAL"
    row.override_by = user_id
    row.override_at = now
    row.manual_reason = (reason or "").strip() or None
    row.is_deleted = False
    # Placeholder until the engine judges the day below (the context load can
    # autoflush the new row, and day_status is NOT NULL).
    row.day_status = row.day_status or "PRESENT"

    ctx = await policy.PolicyContext.load(
        session, branch_id=branch_id, staff=[staff], start=day, end=day,
        tz_name=tz_name, with_punches=False,
    )
    await policy.rebuild_day(session, ctx, staff, day, row)
    return row


async def _punches_for_day(
    session: AsyncSession,
    staff_id: uuid.UUID,
    branch_id: uuid.UUID,
    start: datetime,
    end: datetime,
) -> list[StaffRawPunchLog]:
    return list((await session.execute(
        select(StaffRawPunchLog)
        .where(
            StaffRawPunchLog.staff_id == staff_id,
            StaffRawPunchLog.branch_id == branch_id,
            StaffRawPunchLog.punch_timestamp >= start,
            StaffRawPunchLog.punch_timestamp < end,
            StaffRawPunchLog.is_deleted == False,  # noqa: E712
        )
        .order_by(StaffRawPunchLog.punch_timestamp)
    )).scalars().all())


async def rebuild_daily(
    session: AsyncSession,
    *,
    staff_id: uuid.UUID,
    branch_id: uuid.UUID,
    day: date,
    tz_name: str | None = None,
) -> StaffDailyAttendance | None:
    """Recompute a staff member's day row from punches through the policy
    engine (shift / first-lecture reference, flags, fine). Idempotent. A MANUAL
    row keeps its hand-entered times but is re-judged."""
    from app.modules.attendance.services import staff_policy_service as policy

    tz_name = tz_name or await branch_timezone(session, branch_id)
    staff = (await session.execute(
        select(Staff).where(Staff.id == staff_id)
    )).scalar_one_or_none()
    if staff is None:
        return None
    existing = await _get_row(session, staff_id, day)
    ctx = await policy.PolicyContext.load(
        session, branch_id=branch_id, staff=[staff], start=day, end=day, tz_name=tz_name,
    )
    return await policy.rebuild_day(session, ctx, staff, day, existing)


async def rebuild(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    affected_staff: list[tuple[uuid.UUID, datetime]],
    tz_name: str | None = None,
) -> int:
    """Recompute staff day rows for the (staff, local-day) cells a fresh ingest
    touched. Mirrors ``daily_service.rebuild_after_ingest`` for staff (there is
    no lecture-projection Layer 2 for staff). Returns rows rebuilt."""
    if not affected_staff:
        return 0
    tz_name = tz_name or await branch_timezone(session, branch_id)
    cells: set[tuple[uuid.UUID, date]] = {
        (staff_id, local_date_of(ts, tz_name)) for staff_id, ts in affected_staff
    }
    for staff_id, day in cells:
        await rebuild_daily(
            session, staff_id=staff_id, branch_id=branch_id, day=day, tz_name=tz_name
        )
    return len(cells)


def _weekly_off_days(staff: Staff) -> set[int]:
    raw = (
        staff.weekly_off_days
        if staff.weekly_off_days is not None
        else get_settings().STAFF_WEEKLY_OFF_DAYS
    )
    return {int(p) for p in (raw or "").split(",") if p.strip().isdigit()}


async def day_register(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    day: date,
    department_id: uuid.UUID | None = None,
) -> list[dict]:
    """Per-staff attendance for a single local day — the staff twin of the
    student Day Register. Returns one row per staff (emp_code, name, department,
    IN/OUT, work/OT minutes, day_status), whether or not they punched. A staff
    with no computed row for the day resolves to WO (weekly-off) or ABSENT."""
    from app.modules.staff.models.staff_models import Department

    tz_name = await branch_timezone(session, branch_id)
    tz = get_tz(tz_name)

    q = select(Staff).where(
        Staff.branch_id == branch_id, Staff.is_deleted == False  # noqa: E712
    )
    if department_id is not None:
        q = q.where(Staff.department_id == department_id)
    staff = list((await session.execute(q.order_by(Staff.emp_code))).scalars().all())

    dept_names = {
        d.id: d.name
        for d in (await session.execute(
            select(Department).where(
                Department.branch_id == branch_id,
                Department.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }

    day_rows = (await session.execute(
        select(StaffDailyAttendance).where(
            StaffDailyAttendance.branch_id == branch_id,
            StaffDailyAttendance.attendance_date == day,
            StaffDailyAttendance.is_deleted == False,  # noqa: E712
        )
    )).scalars().all()
    by_staff = {r.staff_id: r for r in day_rows}

    # Resolve "Manually Marked by" labels (Name + Role) for the manual rows.
    marked_by_labels = await _marked_by_labels(
        session, {r.override_by for r in day_rows if r.source == "MANUAL" and r.override_by}
    )

    def fmt_t(dt: datetime | None) -> str | None:
        if dt is None:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(tz).strftime("%H:%M")

    from app.modules.attendance.services import staff_policy_service as policy

    ctx = await policy.PolicyContext.load(
        session, branch_id=branch_id, staff=staff, start=day, end=day,
        tz_name=tz_name, with_punches=False,
    )
    from app.modules.attendance.services import staff_fine_review_service as review

    intimations = await review.intimations_by_day(
        session, branch_id=branch_id, start=day, end=day)
    early_leaves = await review.intimations_by_day(
        session, branch_id=branch_id, start=day, end=day, kind="EARLY_LEAVE")
    from app.modules.attendance.services import staff_wof_service

    wof = await staff_wof_service.wof_dates(
        session, branch_id=branch_id, staff=staff, start=day, end=day)

    out: list[dict] = []
    for s in staff:
        r = by_staff.get(s.id)
        shift = ctx.shift_for(s, day)
        fig = policy.day_figures(r, s, tz_name, ctx.slabs) if r is not None else None
        if r is None:
            if day in ctx.holidays:
                status = "HOLIDAY"
            else:
                status = "WO" if shift.is_off else "ABSENT"
        else:
            status = r.day_status
        if status == "ABSENT" and day in wof.get(s.id, ()):
            status = staff_wof_service.WOF  # inside the month's WOF allowance (§3)
        out.append({
            "staff_id": s.id,
            "emp_code": s.emp_code,
            "name": " ".join(p for p in (s.title, s.first_name, s.last_name) if p),
            "department": dept_names.get(s.department_id, "—"),
            "in_time": fmt_t(r.first_in) if r else None,
            "out_time": fmt_t(r.last_out) if r else None,
            "work_minutes": (r.work_minutes or 0) if r else 0,
            "ot_minutes": (r.ot_minutes or 0) if r else 0,
            "status": status,
            "missed_signoff": bool(r and r.signoff == "MISSING"),
            "entry_type": (r.source if r else None),
            "marked_by": (
                marked_by_labels.get(r.override_by, "Not available")
                if r and r.source == "MANUAL"
                else None
            ),
            "marked_at": (fmt_t(r.override_at) if r and r.source == "MANUAL" else None),
            "manual_reason": (r.manual_reason if r and r.source == "MANUAL" else None),
            "staff_type": s.staff_type or policy.NON_TEACHING,
            "shift_start": (r.shift_start_applied if r and r.evaluated_at else shift.start),
            "shift_end": (r.shift_end_applied if r and r.evaluated_at else shift.end),
            "reference_kind": fig["reference_kind"] if fig else None,
            "reference": fig["reference"] if fig else None,
            "late_minutes": fig["late_minutes"] if fig else 0,
            "fine": fig["fine"] if fig else 0.0,
            "fine_original": fig["fine_raw"] if fig else 0.0,
            "fine_decision": fig["fine_decision"] if fig else None,
            "flags": fig["flags"] if fig else [],
            "intimation": _intimation_brief(intimations.get((s.id, day))),
            "early_leave": _intimation_brief(early_leaves.get((s.id, day))),
        })
    return out


def _intimation_brief(i) -> dict | None:
    if i is None:
        return None
    return {"expected_arrival": i.expected_arrival, "reason": i.reason}


async def _marked_by_labels(
    session: AsyncSession, user_ids: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """{user_id: "First Last (Role)"} for manual-entry attribution. A user with
    no resolvable role shows just the name; an unknown id → "Not available"."""
    if not user_ids:
        return {}
    from app.modules.auth.models.auth_models import Role, User, UserRole

    names = {
        uid: f"{fn} {ln}".strip()
        for uid, fn, ln in (await session.execute(
            select(User.id, User.first_name, User.last_name).where(User.id.in_(user_ids))
        )).all()
    }
    roles: dict[uuid.UUID, str] = {}
    for uid, role_name in (await session.execute(
        select(UserRole.user_id, Role.display_name)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id.in_(user_ids), UserRole.is_deleted == False)  # noqa: E712
    )).all():
        roles.setdefault(uid, role_name)  # first role wins
    out: dict[uuid.UUID, str] = {}
    for uid in user_ids:
        name = names.get(uid)
        if not name:
            out[uid] = "Not available"
        elif roles.get(uid):
            out[uid] = f"{name} ({roles[uid]})"
        else:
            out[uid] = name
    return out
