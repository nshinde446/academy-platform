"""Month setup and lifecycle (§1/§6/§12).

Super Admin sets the required days and declares paid holidays, and moves a month
OPEN → CLOSED → LOCKED (with Super-Admin-only reopen). Every change to days,
settings or lifecycle is written to the existing audit log with who/what/when and
the old/new values; editing a CLOSED/LOCKED month (or reopening) recomputes that
month and every later one (§12).
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.services import audit_service
from app.modules.payroll.models.payroll_models import (
    ExtraDayRequest,
    PayrollMonthHoliday,
    PayrollMonthSettings,
)
from app.modules.payroll.services import (
    config_service,
    explain_service,
    payroll_service,
    request_service,
)
from app.modules.staff.models.staff_models import Staff


async def _recompute_and_expire(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    year: int,
    month: int,
    user_id: uuid.UUID,
) -> None:
    """Recompute this month and every later CLOSED/LOCKED month, then auto-expire
    any active request whose shortfall the balance now covers (§5/§12)."""
    await payroll_service.recompute_from(
        session, branch_id=branch_id, year=year, month=month, user_id=user_id
    )
    rows = (await session.execute(
        select(PayrollMonthSettings).where(
            PayrollMonthSettings.branch_id == branch_id,
            PayrollMonthSettings.is_deleted == False,  # noqa: E712
            PayrollMonthSettings.lifecycle.in_(("CLOSED", "LOCKED")),
        )
    )).scalars().all()
    for s in rows:
        if (s.year, s.month) >= (year, month):
            await request_service.expire_covered(
                session, branch_id=branch_id, year=s.year, month=s.month, user_id=user_id
            )


async def _get(
    session: AsyncSession, branch_id: uuid.UUID, year: int, month: int
) -> PayrollMonthSettings | None:
    return (await session.execute(
        select(PayrollMonthSettings).where(
            PayrollMonthSettings.branch_id == branch_id,
            PayrollMonthSettings.year == year,
            PayrollMonthSettings.month == month,
            PayrollMonthSettings.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()


async def _holidays(
    session: AsyncSession, branch_id: uuid.UUID, year: int, month: int
) -> list[PayrollMonthHoliday]:
    return list((await session.execute(
        select(PayrollMonthHoliday).where(
            PayrollMonthHoliday.branch_id == branch_id,
            PayrollMonthHoliday.year == year,
            PayrollMonthHoliday.month == month,
            PayrollMonthHoliday.is_deleted == False,  # noqa: E712
        ).order_by(PayrollMonthHoliday.holiday_date)
    )).scalars().all())


_WEEKDAY = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def calendar_days(
    year: int, month: int, weekly_offs: set[int], holiday_dates: list[date]
) -> dict:
    """Suggested required days = days in month - weekly offs. Holidays are NOT
    subtracted: the engine already handles them (credited as worked days, or
    taken off required days under "reduce_required"), so subtracting here would
    count them twice. ``holidays`` is returned for display only."""
    total = calendar.monthrange(year, month)[1]
    offs = sum(
        1 for d in range(1, total + 1) if date(year, month, d).weekday() in weekly_offs
    )
    hol = len({h for h in holiday_dates if h.weekday() not in weekly_offs})
    return {
        "days_in_month": total,
        "weekly_offs": offs,
        "weekly_off_names": [_WEEKDAY[d] for d in sorted(weekly_offs)],
        "holidays": hol,
        "suggested_required": float(max(0, total - offs)),
    }


def _opt(v) -> float | None:
    return float(v) if v is not None else None


async def get_month(
    session: AsyncSession, branch_id: uuid.UUID, year: int, month: int
) -> dict:
    s = await _get(session, branch_id, year, month)
    holidays = await _holidays(session, branch_id, year, month)
    start = await config_service.start_month(session)
    return {
        "year": year,
        "month": month,
        "required_days": float(s.required_days) if s else 0.0,
        "required_days_teaching": _opt(s.required_days_teaching) if s else None,
        "required_days_non_teaching": _opt(s.required_days_non_teaching) if s else None,
        "lifecycle": s.lifecycle if s else "NOT_SET",
        "notes": s.notes if s else None,
        "calendar": calendar_days(
            year, month, await config_service.weekly_off_days(session),
            [h.holiday_date for h in holidays],
        ),
        "practice": start is not None and (year, month) < start,
        "payroll_start": explain_service.month_label(*start) if start else None,
        "holidays": [
            {
                "id": str(h.id), "holiday_date": h.holiday_date, "title": h.title,
                "kind": h.kind, "credit_days": float(h.credit_days),
            }
            for h in holidays
        ],
    }


async def list_months(
    session: AsyncSession, branch_id: uuid.UUID, year: int | None = None
) -> list[dict]:
    q = select(PayrollMonthSettings).where(
        PayrollMonthSettings.branch_id == branch_id,
        PayrollMonthSettings.is_deleted == False,  # noqa: E712
    )
    if year is not None:
        q = q.where(PayrollMonthSettings.year == year)
    rows = (await session.execute(
        q.order_by(PayrollMonthSettings.year.desc(), PayrollMonthSettings.month.desc())
    )).scalars().all()
    return [
        {
            "year": r.year, "month": r.month,
            "required_days": float(r.required_days),
            "lifecycle": r.lifecycle, "notes": r.notes, "holidays": [],
        }
        for r in rows
    ]


async def upsert_month(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    year: int,
    month: int,
    required_days: float,
    notes: str | None,
    reason: str | None,
    user_id: uuid.UUID,
    ip: str | None,
    required_days_teaching: float | None = None,
    required_days_non_teaching: float | None = None,
) -> dict:
    """Create or update a month's required days (§1), optionally with separate
    targets for teaching and non-teaching staff. Editing a CLOSED/LOCKED
    month needs a reason and triggers a recompute of that month and later ones
    (§12). All changes are audited."""
    if not 1 <= month <= 12:
        raise HTTPException(status_code=422, detail="month must be 1–12")
    s = await _get(session, branch_id, year, month)
    old = None
    if s is None:
        s = PayrollMonthSettings(
            branch_id=branch_id, year=year, month=month,
            required_days=required_days, notes=notes, lifecycle="OPEN",
            required_days_teaching=required_days_teaching,
            required_days_non_teaching=required_days_non_teaching,
            created_by=user_id,
        )
        session.add(s)
        action = "Create Payroll Month"
    else:
        if s.lifecycle in ("CLOSED", "LOCKED") and not reason:
            raise HTTPException(
                status_code=422,
                detail="A reason is required to change a closed or locked month",
            )
        old = {
            "required_days": float(s.required_days), "notes": s.notes,
            "required_days_teaching": _opt(s.required_days_teaching),
            "required_days_non_teaching": _opt(s.required_days_non_teaching),
        }
        s.required_days = required_days
        s.required_days_teaching = required_days_teaching
        s.required_days_non_teaching = required_days_non_teaching
        s.notes = notes
        s.updated_by = user_id
        action = "Update Payroll Month"
    await session.flush()

    recomputed = False
    if s.lifecycle in ("CLOSED", "LOCKED"):
        await _recompute_and_expire(
            session, branch_id=branch_id, year=year, month=month, user_id=user_id
        )
        recomputed = True

    await audit_service.log_action(
        session, user_id=user_id, action=action,
        table_name="payroll_month_settings", record_id=s.id,
        old_values=old,
        new_values={
            "required_days": required_days, "notes": notes,
            "required_days_teaching": required_days_teaching,
            "required_days_non_teaching": required_days_non_teaching,
            "reason": reason, "recomputed": recomputed,
        },
        ip_address=ip, branch_id=branch_id,
    )
    return await get_month(session, branch_id, year, month)


async def add_holiday(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    year: int,
    month: int,
    holiday_date: date,
    title: str,
    kind: str,
    credit_days: float,
    user_id: uuid.UUID,
    ip: str | None,
) -> dict:
    if holiday_date.year != year or holiday_date.month != month:
        raise HTTPException(
            status_code=422, detail="Holiday date must fall in the given month"
        )
    h = PayrollMonthHoliday(
        branch_id=branch_id, year=year, month=month, holiday_date=holiday_date,
        title=title, kind=kind, credit_days=credit_days, created_by=user_id,
    )
    session.add(h)
    await session.flush()
    await audit_service.log_action(
        session, user_id=user_id, action="Add Payroll Holiday",
        table_name="payroll_month_holidays", record_id=h.id,
        new_values={"date": str(holiday_date), "title": title, "kind": kind,
                    "credit_days": credit_days},
        ip_address=ip, branch_id=branch_id,
    )
    # A closed month that gains a holiday must be recomputed.
    s = await _get(session, branch_id, year, month)
    if s and s.lifecycle in ("CLOSED", "LOCKED"):
        await _recompute_and_expire(
            session, branch_id=branch_id, year=year, month=month, user_id=user_id
        )
    return await get_month(session, branch_id, year, month)


async def remove_holiday(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    holiday_id: uuid.UUID,
    user_id: uuid.UUID,
    ip: str | None,
) -> dict:
    h = (await session.execute(
        select(PayrollMonthHoliday).where(
            PayrollMonthHoliday.id == holiday_id,
            PayrollMonthHoliday.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    if h is None or h.branch_id != branch_id:
        raise HTTPException(status_code=404, detail="Holiday not found")
    h.is_deleted = True
    h.updated_by = user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=user_id, action="Remove Payroll Holiday",
        table_name="payroll_month_holidays", record_id=h.id,
        old_values={"date": str(h.holiday_date), "title": h.title},
        ip_address=ip, branch_id=branch_id,
    )
    s = await _get(session, branch_id, h.year, h.month)
    if s and s.lifecycle in ("CLOSED", "LOCKED"):
        await _recompute_and_expire(
            session, branch_id=branch_id, year=h.year, month=h.month, user_id=user_id
        )
    return await get_month(session, branch_id, h.year, h.month)


# ── pre-close checks ──────────────────────────────────────────────────────────

# A staff member below this share of the required days is flagged as "is the
# attendance synced?" before closing.
_LOW_ATTENDANCE_SHARE = 0.25
# Mid-month low-attendance check waits for a few working days of data.
_LOW_ATTENDANCE_MIN_ELAPSED = 3


def _shown(names: list[str]) -> str:
    return ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")


async def _staff_names(session: AsyncSession, branch_id: uuid.UUID) -> dict:
    return {
        s.id: " ".join(p for p in (s.first_name, s.last_name) if p)
        for s in (await session.execute(
            select(Staff).where(
                Staff.branch_id == branch_id, Staff.is_deleted == False,  # noqa: E712
            )
        )).scalars().all()
    }


async def checks(
    session: AsyncSession,
    branch_id: uuid.UUID,
    year: int,
    month: int,
    *,
    today: date | None = None,
) -> dict:
    """Sanity checks shown before a month is finalised. ``error`` items block
    closing; ``warning`` items need a conscious confirm."""
    items: list[dict] = []

    def add(level: str, code: str, message: str) -> None:
        items.append({"level": level, "code": code, "message": message})

    from app.modules.payroll.services import report_service

    s = await _get(session, branch_id, year, month)
    start = await config_service.start_month(session)
    today = today or await report_service.local_today(session, branch_id)
    total = calendar.monthrange(year, month)[1]
    label = explain_service.month_label(year, month)

    low: list[str] = []
    pending = 0
    if s is None:
        add("error", "not_set_up", f"{label} is not set up yet. Set the required days first.")
    else:
        if start is not None and (year, month) < start:
            add("error", "practice", (
                f"{label} is before payroll go-live "
                f"({explain_service.month_label(*start)}). Practice months can be "
                "previewed but not finalised."
            ))
        req = float(s.required_days)
        cal = calendar_days(
            year, month, await config_service.weekly_off_days(session),
            [h.holiday_date for h in await _holidays(session, branch_id, year, month)],
        )
        if req > total:
            add("error", "required_too_high",
                f"Required days ({explain_service.n(req)}) is more than the "
                f"{total} days in {label}.")
        elif req > cal["suggested_required"]:
            add("warning", "required_above_calendar",
                f"Required days ({explain_service.n(req)}) is above the "
                f"{explain_service.n(cal['suggested_required'])} working days in "
                f"{label} after weekly offs and holidays.")
        if req == 0:
            add("warning", "required_zero", "Required days is 0, so everyone will show as extra.")
        if today < date(year, month, total):
            add("warning", "month_not_over",
                f"{label} is not over yet. Attendance after today will not be counted.")

        comps = await payroll_service.preview_month(
            session, branch_id=branch_id, year=year, month=month
        )
        names = await _staff_names(session, branch_id)
        if comps and all(c.present_days == 0 for c in comps):
            add("error", "no_attendance",
                "No attendance at all is recorded for this month. Check the "
                "biometric sync before finalising.")
        elif req > 0 and report_service.month_running(s.lifecycle, year, month, today):
            # Mid-month, compare with the days expected so far, not the whole
            # month (on 2 Dec everyone is "under a quarter of 27").
            p = await report_service._progress(session, branch_id, year, month, today)
            if p["elapsed"] >= _LOW_ATTENDANCE_MIN_ELAPSED:
                for c in comps:
                    expected, counted = report_service.progress_counts(
                        c.effective_required or req, p, c.day_credits
                    )
                    if expected > 0 and counted < expected * _LOW_ATTENDANCE_SHARE:
                        low.append(names.get(c.staff_id, "?"))
            if low:
                add("warning", "low_attendance",
                    f"{len(low)} staff worked under a quarter of the days expected "
                    f"so far ({_shown(low)}). Is their attendance synced?")
        elif req > 0:
            low = [
                names.get(c.staff_id, "?") for c in comps
                if c.present_days + c.paid_leave_days < req * _LOW_ATTENDANCE_SHARE
            ]
            if low:
                add("warning", "low_attendance",
                    f"{len(low)} staff worked under a quarter of the required days "
                    f"({_shown(low)}). Is their attendance synced?")

        pending = len((await session.execute(
            select(ExtraDayRequest.id).where(
                ExtraDayRequest.branch_id == branch_id,
                ExtraDayRequest.is_deleted == False,  # noqa: E712
                ExtraDayRequest.request_status == "PENDING",
                ExtraDayRequest.source_year == year,
                ExtraDayRequest.source_month == month,
            )
        )).all())
        if pending:
            add("warning", "pending_requests",
                f"{pending} extra-day request{'s are' if pending != 1 else ' is'} "
                "still waiting for a decision.")

        earlier_open = [
            explain_service.month_label(r.year, r.month)
            for r in sorted(
                (await session.execute(
                    select(PayrollMonthSettings).where(
                        PayrollMonthSettings.branch_id == branch_id,
                        PayrollMonthSettings.is_deleted == False,  # noqa: E712
                        PayrollMonthSettings.lifecycle == "OPEN",
                    )
                )).scalars().all(),
                key=lambda r: (r.year, r.month),
            )
            if (r.year, r.month) < (year, month)
            and not (start is not None and (r.year, r.month) < start)
        ]
        if earlier_open:
            add("warning", "earlier_open",
                f"{', '.join(earlier_open)} is still open, so the banked "
                "days carried into this month may still change.")

    return {
        "year": year,
        "month": month,
        "can_close": not any(i["level"] == "error" for i in items),
        "items": items,
        "low_attendance": len(low),
        "pending_requests": pending,
    }


# Allowed lifecycle transitions (§6).
_TRANSITIONS = {
    ("OPEN", "close"): "CLOSED",
    ("CLOSED", "lock"): "LOCKED",
    ("CLOSED", "reopen"): "OPEN",
    ("LOCKED", "reopen"): "OPEN",
}


async def change_lifecycle(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    year: int,
    month: int,
    verb: str,  # close | lock | reopen
    reason: str | None,
    user_id: uuid.UUID,
    ip: str | None,
) -> dict:
    s = await _get(session, branch_id, year, month)
    if s is None:
        raise HTTPException(status_code=404, detail="Month is not set up")
    target = _TRANSITIONS.get((s.lifecycle, verb))
    if target is None:
        raise HTTPException(
            status_code=422,
            detail=f"Cannot {verb} a month that is {s.lifecycle}",
        )
    if verb == "reopen" and not reason:
        raise HTTPException(status_code=422, detail="Reopening needs a reason")

    old_status = s.lifecycle
    if verb == "close":
        result = await checks(session, branch_id, year, month)
        if not result["can_close"]:
            first = next(i for i in result["items"] if i["level"] == "error")
            raise HTTPException(status_code=422, detail=first["message"])
        # close_month writes the ledger + snapshots and sets CLOSED.
        await payroll_service.close_month(
            session, branch_id=branch_id, year=year, month=month, user_id=user_id
        )
        # A freshly closed month may already be covered by the balance.
        await request_service.expire_covered(
            session, branch_id=branch_id, year=year, month=month, user_id=user_id
        )
        # Freeze each staff member's leave carry-forward for this month
        # (DOC-20261221 §1, point 4).
        from app.modules.teacher_portal.services import wof_service

        await wof_service.freeze_month(session, branch_id=branch_id, year=year, month=month)
    else:
        s.lifecycle = target
        s.updated_by = user_id
        await session.flush()
        if verb == "reopen":
            # Its leave carry-forward figures become live again (DOC-20261221 §1).
            from app.modules.teacher_portal.services import wof_service

            await wof_service.unfreeze_month(session, branch_id=branch_id, year=year, month=month)
            # Recompute later months now that this one is editable again (§6).
            await _recompute_and_expire(
                session, branch_id=branch_id, year=year, month=month, user_id=user_id
            )

    await audit_service.log_action(
        session, user_id=user_id, action=f"Payroll Month {verb.title()}",
        table_name="payroll_month_settings", record_id=s.id,
        old_values={"lifecycle": old_status},
        new_values={"lifecycle": target, "reason": reason},
        ip_address=ip, branch_id=branch_id,
    )
    return await get_month(session, branch_id, year, month)
