"""Start payroll fresh from a given month.

Used when a branch adopts payroll "for real" after trial months: every month
before the start is retired and every staff member enters the start month with a
0 off-day balance, so its report shows Opening 0 instead of balances carried
from trial data.

What it does (all audited, nothing hard-deleted):
- soft-deletes the earlier months' settings, holidays and frozen snapshots, so
  they drop out of Month Setup, the report and the Opening Balances lock;
- cancels any still-active extra-day request raised from an earlier month (an
  approved one would otherwise add make-up days to the start month);
- appends one ``fresh_start`` ledger row per staff with a non-zero balance,
  dated the month before the start, bringing the balance to 0. The append-only
  ledger keeps the old rows, so the staff ledger still shows what happened.

It is refused once the start month or any later month is CLOSED/LOCKED: those
figures were frozen on the old balances. Reopen them first.

Afterwards the Opening Balances screen unlocks, so real pre-system balances can
still be seeded for the start month if the client wants them.
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.services import audit_service
from app.modules.payroll.models.payroll_models import (
    ExtraDayRequest,
    ExtraDayRequestHistory,
    PayrollMonthHoliday,
    PayrollMonthSettings,
    PayrollStaffMonth,
)
from app.modules.payroll.services import config_service, ledger_service
from app.modules.staff.models.staff_models import Staff

_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


def _key(year: int, month: int) -> int:
    return year * 12 + (month - 1)


def _prev(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _label(y: int, m: int) -> str:
    return f"{_MONTHS[m - 1]} {y}"


async def _plan(
    session: AsyncSession, branch_id: uuid.UUID, year: int, month: int
) -> dict:
    if not 1 <= month <= 12:
        raise HTTPException(status_code=422, detail="month must be 1–12")
    start = _key(year, month)

    settings = (await session.execute(
        select(PayrollMonthSettings).where(
            PayrollMonthSettings.branch_id == branch_id,
            PayrollMonthSettings.is_deleted == False,  # noqa: E712
        )
    )).scalars().all()
    earlier = sorted(
        (s for s in settings if _key(s.year, s.month) < start),
        key=lambda s: (s.year, s.month),
    )
    blocking = sorted(
        (s for s in settings
         if _key(s.year, s.month) >= start and s.lifecycle in ("CLOSED", "LOCKED")),
        key=lambda s: (s.year, s.month),
    )

    staff = (await session.execute(
        select(Staff).where(
            Staff.branch_id == branch_id, Staff.is_deleted == False,  # noqa: E712
        ).order_by(Staff.emp_code)
    )).scalars().all()
    balances = []
    for s in staff:
        bal = await ledger_service.balance_before(session, s.id, year, month)
        if bal != 0:
            balances.append((s, bal))

    requests = [
        r for r in (await session.execute(
            select(ExtraDayRequest).where(
                ExtraDayRequest.branch_id == branch_id,
                ExtraDayRequest.is_deleted == False,  # noqa: E712
                ExtraDayRequest.request_status.in_(("PENDING", "APPROVED")),
            )
        )).scalars().all()
        if _key(r.source_year, r.source_month) < start
    ]
    return {
        "earlier": earlier, "blocking": blocking,
        "balances": balances, "requests": requests,
    }


def _summary(year: int, month: int, plan: dict) -> dict:
    return {
        "start_year": year,
        "start_month": month,
        "months_cleared": [_label(s.year, s.month) for s in plan["earlier"]],
        "staff_reset": len(plan["balances"]),
        "requests_cancelled": len(plan["requests"]),
        "blocked_by": [_label(s.year, s.month) for s in plan["blocking"]],
    }


async def preview(
    session: AsyncSession, *, branch_id: uuid.UUID, year: int, month: int
) -> dict:
    """What a fresh start from (year, month) would change — nothing is written."""
    return _summary(year, month, await _plan(session, branch_id, year, month))


async def start_fresh(
    session: AsyncSession,
    *,
    branch_id: uuid.UUID,
    year: int,
    month: int,
    reason: str | None,
    user_id: uuid.UUID,
    ip: str | None,
) -> dict:
    if not reason or not reason.strip():
        raise HTTPException(status_code=422, detail="A reason is required")
    plan = await _plan(session, branch_id, year, month)
    if plan["blocking"]:
        names = ", ".join(_label(s.year, s.month) for s in plan["blocking"])
        raise HTTPException(
            status_code=409,
            detail=f"{names} is already closed. Reopen it before starting fresh.",
        )

    start = _key(year, month)
    for s in plan["earlier"]:
        s.is_deleted = True
        s.updated_by = user_id
    for h in (await session.execute(
        select(PayrollMonthHoliday).where(
            PayrollMonthHoliday.branch_id == branch_id,
            PayrollMonthHoliday.is_deleted == False,  # noqa: E712
        )
    )).scalars().all():
        if _key(h.year, h.month) < start:
            h.is_deleted = True
            h.updated_by = user_id
    for sn in (await session.execute(
        select(PayrollStaffMonth).where(
            PayrollStaffMonth.branch_id == branch_id,
            PayrollStaffMonth.is_deleted == False,  # noqa: E712
        )
    )).scalars().all():
        if _key(sn.year, sn.month) < start:
            sn.is_deleted = True
            sn.updated_by = user_id

    note = f"Payroll fresh start from {_label(year, month)}"
    for r in plan["requests"]:
        old = r.request_status
        r.request_status = "CANCELLED"
        r.decided_by = user_id
        r.updated_by = user_id
        session.add(ExtraDayRequestHistory(
            request_id=r.id, from_status=old, to_status="CANCELLED",
            changed_by=user_id, note=note,
        ))

    py, pm = _prev(year, month)
    for staff, bal in plan["balances"]:
        await ledger_service.append_fresh_start(
            session, staff_id=staff.id, branch_id=branch_id, year=py, month=pm,
            from_balance=bal, note=note, user_id=user_id,
        )
    # Record the go-live month: earlier months become practice runs that can be
    # previewed but never closed, so trial data can't leak into balances again.
    await config_service.set_values(
        session, {"payroll_start_month": f"{year}-{month:02d}"}, user_id=user_id
    )
    await session.flush()

    summary = _summary(year, month, plan)
    await audit_service.log_action(
        session, user_id=user_id, action="Payroll Fresh Start",
        table_name="payroll_month_settings", record_id=user_id,
        new_values={**summary, "reason": reason.strip()},
        ip_address=ip, branch_id=branch_id,
    )
    return summary
