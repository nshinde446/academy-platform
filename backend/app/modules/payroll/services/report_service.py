"""Monthly payroll attendance report and the per-staff ledger (§7/§4).

The report is a live preview while the month is OPEN (computed, nothing written)
and the frozen snapshot once it is CLOSED/LOCKED. One shared row shape feeds the
screen and every export so the numbers always match.
"""

from __future__ import annotations

import uuid

import calendar
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.payroll.models.payroll_models import (
    CarryForwardLedger,
    PayrollMonthSettings,
    PayrollStaffMonth,
)
from app.modules.attendance.services.daily_service import branch_timezone
from app.modules.attendance.time_utils import get_tz
from app.modules.payroll.services import (
    calc_service,
    config_service,
    explain_service,
    ledger_service,
    payroll_service,
)
from app.modules.staff.models.staff_models import Department, Staff


def _staff_name(s: Staff) -> str:
    return " ".join(p for p in (s.title, s.first_name, s.last_name) if p)


async def _staff_and_depts(
    session: AsyncSession,
    branch_id: uuid.UUID,
    *,
    department_id: uuid.UUID | None,
    staff_id: uuid.UUID | None,
) -> tuple[list[Staff], dict[uuid.UUID, str]]:
    q = select(Staff).where(
        Staff.branch_id == branch_id, Staff.is_deleted == False,  # noqa: E712
    )
    if department_id is not None:
        q = q.where(Staff.department_id == department_id)
    if staff_id is not None:
        q = q.where(Staff.id == staff_id)
    staff = list((await session.execute(q.order_by(Staff.emp_code))).scalars().all())
    depts = {
        d.id: d.name
        for d in (await session.execute(
            select(Department).where(
                Department.branch_id == branch_id,
                Department.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }
    return staff, depts


async def _progress(
    session: AsyncSession, branch_id: uuid.UUID, year: int, month: int, today: date
) -> dict:
    """How far through the month we are, in working days. "So far" runs to
    *yesterday*: today's punches may not all be in yet."""
    from app.modules.payroll.models.payroll_models import PayrollMonthHoliday

    offs = await config_service.weekly_off_days(session)
    last = calendar.monthrange(year, month)[1]
    working = [
        date(year, month, d) for d in range(1, last + 1)
        if date(year, month, d).weekday() not in offs
    ]
    as_of = today - timedelta(days=1)
    elapsed = sum(1 for d in working if d <= as_of)
    holidays = [
        (h.holiday_date, float(h.credit_days))
        for h in (await session.execute(
            select(PayrollMonthHoliday).where(
                PayrollMonthHoliday.branch_id == branch_id,
                PayrollMonthHoliday.year == year,
                PayrollMonthHoliday.month == month,
                PayrollMonthHoliday.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    ]
    return {
        "as_of": as_of,
        "elapsed": elapsed,
        "total": len(working),
        "holidays": holidays,
        "credited": str(await config_service.get_value(session, "holiday_treatment"))
        == "credited",
    }


def _half(v: float) -> float:
    return round(v * 2) / 2


async def local_today(session: AsyncSession, branch_id: uuid.UUID) -> date:
    return datetime.now(get_tz(await branch_timezone(session, branch_id))).date()


def month_running(lifecycle: str | None, year: int, month: int, today: date) -> bool:
    """A draft month whose last day hasn't passed is judged on progress so far."""
    return lifecycle not in ("CLOSED", "LOCKED") and today <= date(
        year, month, calendar.monthrange(year, month)[1]
    )


def progress_counts(
    required: float, p: dict, day_credits: dict[date, float]
) -> tuple[float, float]:
    """(expected so far, counted so far), both up to ``p["as_of"]``.

    Expected = required × (working days gone / working days in the month), to
    the nearest half day. Counted = days worked up to as_of (today's punches
    are left out, like the expected figure) plus paid holidays already passed,
    not double-counting a worked holiday."""
    expected = _half(required * p["elapsed"] / p["total"]) if p["total"] else 0.0
    worked = sum(c for d, c in day_credits.items() if d <= p["as_of"])
    paid = 0.0
    if p["credited"]:
        seen: set = set()
        for d, credit in p["holidays"]:
            if d <= p["as_of"] and d not in seen and d not in day_credits:
                seen.add(d)
                paid += credit
    return min(expected, required), worked + paid


def _apply_progress(row: dict, p: dict, day_credits: dict[date, float]) -> None:
    required = float(row["effective_required"] or row["required_days"])
    expected, counted = progress_counts(required, p, day_credits)
    row["in_progress"] = True
    row["as_of"] = p["as_of"]
    row["elapsed_working_days"] = p["elapsed"]
    row["total_working_days"] = p["total"]
    row["expected_so_far"] = expected
    row["credited_so_far"] = counted


async def monthly_report(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    year: int,
    month: int,
    department_id: uuid.UUID | None = None,
    staff_id: uuid.UUID | None = None,
    today: date | None = None,
) -> dict:
    settings = (await session.execute(
        select(PayrollMonthSettings).where(
            PayrollMonthSettings.branch_id == branch_id,
            PayrollMonthSettings.year == year,
            PayrollMonthSettings.month == month,
            PayrollMonthSettings.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    lifecycle = settings.lifecycle if settings else "NOT_SET"
    start = await config_service.start_month(session)
    # A month before go-live is a practice run: preview only, never closed.
    practice = start is not None and (year, month) < start
    start_label = explain_service.month_label(*start) if start else None

    staff, depts = await _staff_and_depts(
        session, branch_id, department_id=department_id, staff_id=staff_id
    )
    staff_ids = {s.id for s in staff}

    # A draft month that hasn't ended is judged on progress so far, not against
    # the whole month's requirement (on 2 Dec everyone would read "25 short").
    if today is None:
        today = await local_today(session, branch_id)
    progress = None
    if month_running(lifecycle, year, month, today):
        progress = await _progress(session, branch_id, year, month, today)

    # Frozen snapshot for a finalised month; live preview otherwise.
    data: dict[uuid.UUID, dict] = {}
    worked: dict[uuid.UUID, dict] = {}
    if lifecycle in ("CLOSED", "LOCKED"):
        snaps = (await session.execute(
            select(PayrollStaffMonth).where(
                PayrollStaffMonth.branch_id == branch_id,
                PayrollStaffMonth.year == year,
                PayrollStaffMonth.month == month,
            )
        )).scalars().all()
        for sn in snaps:
            if sn.staff_id in staff_ids:
                data[sn.staff_id] = {
                    "required_days": float(sn.required_days),
                    "present_days": float(sn.present_days),
                    "half_days": sn.half_days,
                    "paid_leave_days": float(sn.paid_leave_days),
                    "net_days": float(sn.net_days),
                    "balance_in": float(sn.balance_in),
                    "balance_out": float(sn.balance_out),
                    "uncovered_days": float(sn.uncovered_days),
                    "deferred_days": float(sn.deferred_days),
                    "late_fine_total": float(sn.late_fine_total),
                    "makeup_days": float(sn.makeup_days),
                    "effective_required": float(sn.effective_required),
                    "late_days": int(sn.late_days or 0),
                    "comp_off_days": float(sn.comp_off_days or 0),
                    "flag_counts": dict(sn.flag_counts or {}),
                    "staff_type": sn.staff_type,
                }
    else:
        for comp in await payroll_service.preview_month(
            session, branch_id=branch_id, year=year, month=month
        ):
            if comp.staff_id in staff_ids:
                data[comp.staff_id] = {
                    "required_days": comp.required_days,
                    "present_days": comp.present_days,
                    "half_days": comp.half_days,
                    "paid_leave_days": comp.paid_leave_days,
                    "net_days": comp.net_days,
                    "balance_in": comp.balance_in,
                    "balance_out": comp.balance_out,
                    "uncovered_days": comp.uncovered_days,
                    "deferred_days": 0.0,
                    "late_fine_total": comp.late_fine_total,
                    "makeup_days": comp.makeup_days,
                    "effective_required": comp.effective_required,
                    "late_days": comp.late_days,
                    "comp_off_days": comp.comp_off_days,
                    "flag_counts": comp.flag_counts,
                    "staff_type": comp.staff_type,
                }
                worked[comp.staff_id] = comp.day_credits

    rows: list[dict] = []
    for s in staff:
        d = data.get(s.id, {})
        rows.append({
            "staff_id": str(s.id),
            "emp_code": s.emp_code,
            "name": _staff_name(s),
            "department": depts.get(s.department_id, "—"),
            "designation": s.designation,
            "staff_type": d.get("staff_type") or s.staff_type or "NON_TEACHING",
            "late_days": d.get("late_days", 0),
            "comp_off_days": d.get("comp_off_days", 0.0),
            "flag_counts": d.get("flag_counts", {}),
            "required_days": d.get("required_days", calc_service.required_for(settings, s)),
            "present_days": d.get("present_days", 0.0),
            "half_days": d.get("half_days", 0),
            "paid_leave_days": d.get("paid_leave_days", 0.0),
            "net_days": d.get("net_days", 0.0),
            "balance_in": d.get("balance_in", 0.0),
            "balance_out": d.get("balance_out", 0.0),
            "balance_change": round(
                d.get("balance_out", 0.0) - d.get("balance_in", 0.0), 1
            ),
            "uncovered_days": d.get("uncovered_days", 0.0),
            "deferred_days": d.get("deferred_days", 0.0),
            "late_fine_total": d.get("late_fine_total", 0.0),
            "makeup_days": d.get("makeup_days", 0.0),
            "effective_required": d.get(
                "effective_required", calc_service.required_for(settings, s),
            ),
        })
        if progress is not None:
            _apply_progress(rows[-1], progress, worked.get(s.id, {}))
        explain_service.annotate(rows[-1], year, month)

    totals = {
        "staff_count": len(rows),
        "present_days": round(sum(r["present_days"] for r in rows), 1),
        "uncovered_days": round(sum(r["uncovered_days"] for r in rows), 1),
        "late_fine_total": round(sum(r["late_fine_total"] for r in rows), 2),
        "late_days": sum(r["late_days"] for r in rows),
        "comp_off_days": round(sum(r["comp_off_days"] for r in rows), 1),
        "teaching_count": sum(1 for r in rows if r["staff_type"] == "TEACHING"),
        "non_teaching_count": sum(1 for r in rows if r["staff_type"] != "TEACHING"),
    }
    totals["needs_attention"] = sum(
        1 for r in rows if r["status_tone"] in ("warn", "danger")
    )
    return {
        "year": year, "month": month, "lifecycle": lifecycle,
        "practice": practice, "payroll_start": start_label,
        "in_progress": progress is not None,
        "as_of": progress["as_of"] if progress else None,
        "rows": rows, "totals": totals,
    }


async def staff_ledger(
    session: AsyncSession, *, branch_id: uuid.UUID, staff_id: uuid.UUID
) -> dict:
    staff = (await session.execute(
        select(Staff).where(Staff.id == staff_id, Staff.is_deleted == False)  # noqa: E712
    )).scalar_one_or_none()
    if staff is None or staff.branch_id != branch_id:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Staff not found in this branch")

    entries = (await session.execute(
        select(CarryForwardLedger).where(
            CarryForwardLedger.staff_id == staff_id,
            CarryForwardLedger.branch_id == branch_id,
        ).order_by(CarryForwardLedger.seq)
    )).scalars().all()

    # Resolve "who" names for the created_by column.
    names = await _user_names(session, {e.created_by for e in entries if e.created_by})

    return {
        "staff_id": str(staff.id),
        "emp_code": staff.emp_code,
        "name": _staff_name(staff),
        "current_balance": await ledger_service.current_balance(session, staff_id),
        "months": await staff_history(session, branch_id=branch_id, staff_id=staff_id),
        "rows": [
            {
                "year": e.year, "month": e.month, "seq": e.seq,
                "entry_type": e.entry_type, "days": float(e.days),
                "description": _entry_text(e),
                "running_balance": float(e.running_balance), "note": e.note,
                "created_by": names.get(e.created_by),
                "created_at": e.created_at,
            }
            for e in entries
        ],
    }


_ENTRY_TEXT = {
    "extra_added": "Extra days banked",
    "compensation_used": "Short days taken from the bank",
    "cap_trim": "Extra days over the limit (not banked)",
    "makeup_credit": "Make-up days credited",
    "reversal": "Correction (month recalculated)",
    "manual_adjustment": "Manual adjustment",
    "opening_balance": "Starting banked days entered",
    "fresh_start": "Reset to 0 at payroll go-live",
}


def _entry_text(e: CarryForwardLedger) -> str:
    """Plain-English line for a ledger entry, e.g. "Nov 2026: Short days taken
    from the bank (-25 days), banked days now -25"."""
    what = _ENTRY_TEXT.get(e.entry_type, e.entry_type.replace("_", " ").capitalize())
    d = float(e.days)
    sign = "+" if d > 0 else "−" if d < 0 else ""
    return (
        f"{what} ({sign}{explain_service.days(d)}), "
        f"banked days now {explain_service.n(float(e.running_balance))}"
    )


async def _user_names(
    session: AsyncSession, user_ids: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    if not user_ids:
        return {}
    from app.modules.auth.models.auth_models import User

    return {
        uid: f"{fn} {ln}".strip()
        for uid, fn, ln in (await session.execute(
            select(User.id, User.first_name, User.last_name).where(User.id.in_(user_ids))
        )).all()
    }


# ── per-staff view (month detail + 12-month history) ─────────────────────────

async def staff_month_detail(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    staff_id: uuid.UUID,
    year: int,
    month: int,
) -> dict:
    """One staff member's month: the report row (with status + explanation) plus
    a day-by-day calendar. Feeds the staff page and the payslip, so both match
    the report exactly."""
    import calendar as _cal
    from datetime import date as _date

    from fastapi import HTTPException

    from app.modules.attendance.models.attendance_models import StaffDailyAttendance
    from app.modules.payroll.models.payroll_models import PayrollMonthHoliday

    rep = await monthly_report(
        session, branch_id=branch_id, year=year, month=month, staff_id=staff_id
    )
    if not rep["rows"]:
        raise HTTPException(status_code=404, detail="Staff not found in this branch")
    row = rep["rows"][0]

    total = _cal.monthrange(year, month)[1]
    lo, hi = _date(year, month, 1), _date(year, month, total)
    daily = {
        d.attendance_date: d.day_status
        for d in (await session.execute(
            select(StaffDailyAttendance).where(
                StaffDailyAttendance.staff_id == staff_id,
                StaffDailyAttendance.branch_id == branch_id,
                StaffDailyAttendance.attendance_date >= lo,
                StaffDailyAttendance.attendance_date <= hi,
                StaffDailyAttendance.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }
    holidays = {
        h.holiday_date: h.title
        for h in (await session.execute(
            select(PayrollMonthHoliday).where(
                PayrollMonthHoliday.branch_id == branch_id,
                PayrollMonthHoliday.year == year,
                PayrollMonthHoliday.month == month,
                PayrollMonthHoliday.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }
    offs = await config_service.weekly_off_days(session)
    days = []
    for d in range(1, total + 1):
        day = _date(year, month, d)
        st = daily.get(day)
        if st in ("PRESENT", "LATE"):
            kind = "present" if st == "PRESENT" else "late"
        elif st == "HALF_DAY":
            kind = "half"
        elif day in holidays:
            kind = "holiday"
        elif day.weekday() in offs:
            kind = "weekly_off"
        elif st:
            kind = "absent"
        else:
            kind = "none"
        days.append({"date": day, "kind": kind, "note": holidays.get(day)})
    return {
        "year": year, "month": month, "lifecycle": rep["lifecycle"],
        "practice": rep["practice"], "row": row, "days": days,
    }


async def staff_history(
    session: AsyncSession, *, branch_id: uuid.UUID, staff_id: uuid.UUID, limit: int = 12
) -> list[dict]:
    """The staff member's finalised months (newest last), each with its status
    and a one-line plain summary, for the balance chart and history list."""
    snaps = (await session.execute(
        select(PayrollStaffMonth).where(
            PayrollStaffMonth.branch_id == branch_id,
            PayrollStaffMonth.staff_id == staff_id,
            PayrollStaffMonth.is_deleted == False,  # noqa: E712
        ).order_by(PayrollStaffMonth.year.desc(), PayrollStaffMonth.month.desc())
        .limit(limit)
    )).scalars().all()
    out = []
    for sn in reversed(snaps):
        row = {
            "required_days": float(sn.required_days),
            "effective_required": float(sn.effective_required),
            "makeup_days": float(sn.makeup_days),
            "present_days": float(sn.present_days),
            "half_days": sn.half_days,
            "paid_leave_days": float(sn.paid_leave_days),
            "net_days": float(sn.net_days),
            "balance_in": float(sn.balance_in),
            "balance_out": float(sn.balance_out),
            "uncovered_days": float(sn.uncovered_days),
            "deferred_days": float(sn.deferred_days),
            "late_fine_total": float(sn.late_fine_total),
        }
        code, label = explain_service.status(row)
        out.append({
            "year": sn.year, "month": sn.month,
            "label": explain_service.month_label(sn.year, sn.month),
            "status_code": code, "status_label": label,
            "status_tone": explain_service.TONE[code],
            "present_days": row["present_days"],
            "required_days": row["effective_required"] or row["required_days"],
            "balance_out": row["balance_out"],
            "summary": (
                f"Worked {explain_service.n(row['present_days'] + row['paid_leave_days'])}"
                f" of {explain_service.n(row['effective_required'] or row['required_days'])}"
                f" days: {label}. Banked days now {explain_service.n(row['balance_out'])}."
            ),
        })
    return out
