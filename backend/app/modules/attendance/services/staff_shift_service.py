"""Staff shift setup + attendance policy settings (FRS §3 / §7).

- Day-wise weekly shift per staff member (7 rows), set once and editable any
  time; the same week can be applied to several selected staff at once.
- One-day overrides for a single date.
- The per-branch policy (fine amount/mode, grace, half-day, monthly cap,
  minimum hours default, comp-off for non-teaching, duplicate-punch window).

Editing a shift never rewrites past day records (FRS §9); today's days are
re-judged by the hourly refresh and anything older only by an explicit
recalculation.
"""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import (
    StaffAttendancePolicy,
    StaffShiftOverride,
    StaffShiftPattern,
)
from app.modules.attendance.services import staff_policy_service as policy
from app.modules.attendance.time_utils import parse_hhmm
from app.modules.staff.models.staff_models import Department, Staff

WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _norm(value: str | None) -> str | None:
    hm = parse_hhmm(value) if value not in (None, "") else None
    return f"{hm[0]:02d}:{hm[1]:02d}" if hm else None


def validate_day(
    *, is_off: bool, start: str | None, end: str | None, label: str
) -> tuple[str | None, str | None]:
    """FRS §3/§9: start required unless off; end later than start (no overnight
    shifts in this version). Returns normalised (start, end)."""
    if is_off:
        return None, None
    s, e = _norm(start), _norm(end)
    if s is None:
        raise HTTPException(status_code=422, detail=f"{label}: shift start is required")
    if e is None:
        raise HTTPException(status_code=422, detail=f"{label}: shift end is required")
    if e <= s:
        raise HTTPException(
            status_code=422, detail=f"{label}: shift end must be later than shift start",
        )
    return s, e


def _min_ok(value: int | None, label: str) -> int | None:
    if value is None:
        return None
    if value < 0 or value > 24 * 60:
        raise HTTPException(status_code=422, detail=f"{label}: minimum hours out of range")
    return value or None


async def _branch_staff(
    session: AsyncSession, branch_id: uuid.UUID, staff_ids: list[uuid.UUID] | None = None
) -> list[Staff]:
    q = select(Staff).where(Staff.branch_id == branch_id, Staff.is_deleted == False)  # noqa: E712
    if staff_ids is not None:
        q = q.where(Staff.id.in_(staff_ids))
    return list((await session.execute(q.order_by(Staff.emp_code))).scalars().all())


def _week_view(staff: Staff, patterns: dict[int, StaffShiftPattern]) -> list[dict]:
    out = []
    for wd in range(7):
        p = patterns.get(wd)
        if p is not None:
            out.append({
                "weekday": wd, "is_weekly_off": bool(p.is_weekly_off),
                "shift_start": p.shift_start, "shift_end": p.shift_end,
                "min_work_minutes": p.min_work_minutes,
            })
        else:
            # Not set up yet → show what the engine would fall back to.
            from datetime import timedelta

            # A date that falls on weekday ``wd`` (2026-01-05 is a Monday).
            sample = date(2026, 1, 5) + timedelta(days=wd)
            sh = policy.resolve_shift(sample, staff, None, None)
            out.append({
                "weekday": wd, "is_weekly_off": sh.is_off,
                "shift_start": sh.start, "shift_end": sh.end, "min_work_minutes": None,
            })
    return out


async def overview(
    session: AsyncSession, *, branch_id: uuid.UUID, department_id: uuid.UUID | None = None,
) -> list[dict]:
    """Every staff member with their staff type and weekly shift — the Shift
    Setup screen. ``configured`` is false until a weekly pattern is saved."""
    staff = await _branch_staff(session, branch_id)
    if department_id is not None:
        staff = [s for s in staff if s.department_id == department_id]
    depts = {
        d.id: d.name for d in (await session.execute(
            select(Department).where(Department.branch_id == branch_id)
        )).scalars().all()
    }
    pats: dict[uuid.UUID, dict[int, StaffShiftPattern]] = {}
    if staff:
        for p in (await session.execute(
            select(StaffShiftPattern).where(
                StaffShiftPattern.staff_id.in_([s.id for s in staff]),
                StaffShiftPattern.is_deleted == False,  # noqa: E712
            )
        )).scalars().all():
            pats.setdefault(p.staff_id, {})[p.weekday] = p
    out = []
    for s in staff:
        week = pats.get(s.id, {})
        out.append({
            "staff_id": s.id,
            "emp_code": s.emp_code,
            "name": " ".join(x for x in (s.title, s.first_name, s.last_name) if x),
            "department": depts.get(s.department_id, "—"),
            "designation": s.designation,
            "staff_type": s.staff_type or policy.NON_TEACHING,
            "linked_teacher": s.linked_teacher_id is not None,
            "configured": len(week) == 7,
            "week": _week_view(s, week),
        })
    return out


async def set_week(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    staff_ids: list[uuid.UUID],
    days: list[dict],
    user_id: uuid.UUID | None,
) -> int:
    """Save one weekly shift (7 days) for every selected staff member. Each day
    is validated; the whole call fails if any day is invalid."""
    by_wd = {int(d["weekday"]): d for d in days}
    if sorted(by_wd) != list(range(7)):
        raise HTTPException(status_code=422, detail="Provide all 7 days (Mon–Sun)")
    clean: dict[int, tuple[bool, str | None, str | None, int | None]] = {}
    for wd, d in by_wd.items():
        off = bool(d.get("is_weekly_off"))
        s, e = validate_day(
            is_off=off, start=d.get("shift_start"), end=d.get("shift_end"),
            label=WEEKDAY_NAMES[wd],
        )
        clean[wd] = (off, s, e, None if off else _min_ok(d.get("min_work_minutes"), WEEKDAY_NAMES[wd]))

    staff = await _branch_staff(session, branch_id, staff_ids)
    if len(staff) != len(set(staff_ids)):
        raise HTTPException(status_code=404, detail="Staff not found in this branch")
    existing: dict[tuple[uuid.UUID, int], StaffShiftPattern] = {
        (p.staff_id, p.weekday): p for p in (await session.execute(
            select(StaffShiftPattern).where(
                StaffShiftPattern.staff_id.in_([s.id for s in staff]),
                StaffShiftPattern.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }
    for s in staff:
        for wd, (off, start, end, mn) in clean.items():
            row = existing.get((s.id, wd))
            if row is None:
                row = StaffShiftPattern(
                    staff_id=s.id, branch_id=branch_id, weekday=wd, created_by=user_id,
                )
                session.add(row)
            row.is_weekly_off = off
            row.shift_start = start
            row.shift_end = end
            row.min_work_minutes = mn
            row.updated_by = user_id
    await session.flush()
    return len(staff)


async def list_overrides(
    session: AsyncSession, *, branch_id: uuid.UUID, start: date, end: date,
) -> list[dict]:
    rows = (await session.execute(
        select(StaffShiftOverride, Staff)
        .join(Staff, Staff.id == StaffShiftOverride.staff_id)
        .where(
            StaffShiftOverride.branch_id == branch_id,
            StaffShiftOverride.override_date >= start,
            StaffShiftOverride.override_date <= end,
            StaffShiftOverride.is_deleted == False,  # noqa: E712
        ).order_by(StaffShiftOverride.override_date, Staff.emp_code)
    )).all()
    return [
        {
            "id": o.id, "staff_id": s.id, "emp_code": s.emp_code,
            "name": f"{s.first_name} {s.last_name}".strip(),
            "override_date": o.override_date, "is_weekly_off": bool(o.is_weekly_off),
            "shift_start": o.shift_start, "shift_end": o.shift_end,
            "min_work_minutes": o.min_work_minutes, "reason": o.reason,
        }
        for o, s in rows
    ]


async def upsert_override(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    staff_id: uuid.UUID,
    override_date: date,
    is_weekly_off: bool,
    shift_start: str | None,
    shift_end: str | None,
    min_work_minutes: int | None,
    reason: str | None,
    user_id: uuid.UUID | None,
) -> StaffShiftOverride:
    """One-day shift for a single date (N10). Replaces any override already set
    for that staff + date."""
    if not (await _branch_staff(session, branch_id, [staff_id])):
        raise HTTPException(status_code=404, detail="Staff not found in this branch")
    s, e = validate_day(
        is_off=is_weekly_off, start=shift_start, end=shift_end,
        label=override_date.strftime("%d-%m-%Y"),
    )
    row = (await session.execute(
        select(StaffShiftOverride).where(
            StaffShiftOverride.staff_id == staff_id,
            StaffShiftOverride.override_date == override_date,
            StaffShiftOverride.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    if row is None:
        row = StaffShiftOverride(
            staff_id=staff_id, branch_id=branch_id, override_date=override_date,
            created_by=user_id,
        )
        session.add(row)
    row.is_weekly_off = is_weekly_off
    row.shift_start = s
    row.shift_end = e
    row.min_work_minutes = None if is_weekly_off else _min_ok(min_work_minutes, "Override")
    row.reason = (reason or "").strip() or None
    row.updated_by = user_id
    await session.flush()
    return row


async def delete_override(
    session: AsyncSession, *, branch_id: uuid.UUID, override_id: uuid.UUID,
    user_id: uuid.UUID | None,
) -> None:
    row = (await session.execute(
        select(StaffShiftOverride).where(
            StaffShiftOverride.id == override_id,
            StaffShiftOverride.branch_id == branch_id,
            StaffShiftOverride.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Override not found")
    row.is_deleted = True  # soft delete (db_conventions)
    row.updated_by = user_id
    await session.flush()


# ── Policy ───────────────────────────────────────────────────────────────────

_POLICY_FIELDS = tuple(policy.POLICY_DEFAULTS)


def policy_view(row: StaffAttendancePolicy) -> dict:
    out = {"branch_id": row.branch_id}
    for f in _POLICY_FIELDS:
        v = getattr(row, f)
        if f in ("fixed_fine_amount", "monthly_fine_cap") and v is not None:
            v = float(v)
        out[f] = v
    return out


async def get_policy(session: AsyncSession, branch_id: uuid.UUID) -> dict:
    return policy_view(await policy.get_policy_row(session, branch_id, create=True))


async def update_policy(
    session: AsyncSession, *, branch_id: uuid.UUID, changes: dict, user_id: uuid.UUID | None,
) -> dict:
    row = await policy.get_policy_row(session, branch_id, create=True)
    if "fine_mode" in changes and changes["fine_mode"] not in ("fixed", "slab"):
        raise HTTPException(status_code=422, detail="fine_mode must be fixed or slab")
    for k, v in changes.items():
        if k in _POLICY_FIELDS:
            setattr(row, k, v)
    row.updated_by = user_id
    await session.flush()
    return policy_view(row)
