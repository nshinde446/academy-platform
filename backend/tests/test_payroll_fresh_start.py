"""Payroll fresh start: retire trial months so the start month opens at 0.

The client trialled payroll in earlier months; December's report then showed an
Opening of −35 carried from a November with almost no attendance. A fresh start
from December retires the earlier months and zeroes every carried balance.
"""

import uuid
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import StaffDailyAttendance
from app.modules.payroll.models.payroll_models import (
    CarryForwardLedger,
    ExtraDayRequest,
    PayrollMonthSettings,
    PayrollStaffMonth,
)
from app.modules.payroll.services import (
    config_service,
    fresh_start_service,
    ledger_service,
    month_service,
    opening_balance_service,
    payroll_service,
    report_service,
)
from app.modules.staff.models.staff_models import Department, Staff

BR = uuid.UUID("00000000-0000-0000-0000-000000000001")
USER = uuid.UUID("00000000-0000-0000-0000-000000000100")


async def _staff(db: AsyncSession, emp_code: str) -> Staff:
    dept = (await db.execute(
        select(Department).where(Department.branch_id == BR)
    )).scalars().first()
    if dept is None:
        dept = Department(branch_id=BR, name="MSA", id_range_start=91000, id_range_end=91999)
        db.add(dept)
        await db.flush()
    s = Staff(branch_id=BR, emp_code=emp_code, first_name="Abhishek", last_name="M",
              department_id=dept.id)
    db.add(s)
    await db.flush()
    return s


async def _month(db: AsyncSession, year: int, month: int, required: float) -> None:
    db.add(PayrollMonthSettings(
        branch_id=BR, year=year, month=month, required_days=required, lifecycle="OPEN",
    ))
    await db.flush()


async def _present(db: AsyncSession, staff: Staff, year: int, month: int, n: int) -> None:
    for d in range(1, n + 1):
        db.add(StaffDailyAttendance(
            branch_id=BR, staff_id=staff.id, attendance_date=date(year, month, d),
            day_status="PRESENT", signoff="COMPLETE", source="BIOMETRIC",
        ))
    await db.flush()


async def _trial_november(db: AsyncSession) -> tuple[Staff, Staff]:
    """The prod shape: Nov closed with required 36 → one staff lands at −35."""
    await config_service.set_values(
        db, {"carry_forward_cap": 0, "allow_negative_balance": True}, user_id=USER
    )
    short = await _staff(db, "91000")
    extra = await _staff(db, "91001")
    await _month(db, 2026, 11, 26)
    await _present(db, short, 2026, 11, 1)    # 1 − 26 = −25
    await _present(db, extra, 2026, 11, 28)   # 28 − 26 = +2
    await payroll_service.close_month(db, branch_id=BR, year=2026, month=11, user_id=USER)
    return short, extra


async def _dec_opening(db: AsyncSession) -> dict[str, float]:
    rep = await report_service.monthly_report(db, branch_id=BR, year=2026, month=12)
    return {r["emp_code"]: r["balance_in"] for r in rep["rows"]}


async def test_fresh_start_zeroes_december_opening(db_session, seed_data):
    short, extra = await _trial_november(db_session)
    assert await _dec_opening(db_session) == {"91000": -25.0, "91001": 2.0}

    preview = await fresh_start_service.preview(db_session, branch_id=BR, year=2026, month=12)
    assert preview["months_cleared"] == ["Nov 2026"]
    assert preview["staff_reset"] == 2
    assert preview["blocked_by"] == []
    # Preview writes nothing.
    assert await _dec_opening(db_session) == {"91000": -25.0, "91001": 2.0}

    out = await fresh_start_service.start_fresh(
        db_session, branch_id=BR, year=2026, month=12, reason="Go-live Dec 2026",
        user_id=USER, ip=None,
    )
    assert out["staff_reset"] == 2
    assert await _dec_opening(db_session) == {"91000": 0.0, "91001": 0.0}

    # November is gone from Month Setup and its snapshots are retired.
    assert (await month_service.get_month(db_session, BR, 2026, 11))["lifecycle"] == "NOT_SET"
    snaps = (await db_session.execute(
        select(PayrollStaffMonth).where(PayrollStaffMonth.month == 11)
    )).scalars().all()
    assert snaps and all(s.is_deleted for s in snaps)

    # Ledger keeps history and ends on a fresh_start row at 0.
    rows = (await db_session.execute(
        select(CarryForwardLedger).where(CarryForwardLedger.staff_id == short.id)
        .order_by(CarryForwardLedger.seq)
    )).scalars().all()
    assert rows[-1].entry_type == "fresh_start"
    assert float(rows[-1].days) == 25.0 and float(rows[-1].running_balance) == 0.0
    assert await ledger_service.current_balance(db_session, short.id) == 0.0

    # Opening Balances unlocks so real balances can still be seeded for Dec.
    ob = await opening_balance_service.list_opening_balances(
        db_session, branch_id=BR, effective_year=2026, effective_month=12,
    )
    assert ob["locked"] is False


async def test_december_runs_from_zero_after_fresh_start(db_session, seed_data):
    short, _ = await _trial_november(db_session)
    await fresh_start_service.start_fresh(
        db_session, branch_id=BR, year=2026, month=12, reason="go-live",
        user_id=USER, ip=None,
    )
    await _month(db_session, 2026, 12, 26)
    await _present(db_session, short, 2026, 12, 27)
    snaps = await payroll_service.close_month(
        db_session, branch_id=BR, year=2026, month=12, user_id=USER
    )
    s = next(x for x in snaps if x.staff_id == short.id)
    assert float(s.balance_in) == 0.0
    assert float(s.balance_out) == 1.0


async def test_fresh_start_is_idempotent(db_session, seed_data):
    await _trial_november(db_session)
    for _ in range(2):
        await fresh_start_service.start_fresh(
            db_session, branch_id=BR, year=2026, month=12, reason="go-live",
            user_id=USER, ip=None,
        )
    again = await fresh_start_service.preview(db_session, branch_id=BR, year=2026, month=12)
    assert again["months_cleared"] == [] and again["staff_reset"] == 0


async def test_fresh_start_cancels_requests_from_earlier_months(db_session, seed_data):
    short, _ = await _trial_november(db_session)
    req = ExtraDayRequest(
        branch_id=BR, staff_id=short.id, source_year=2026, source_month=11,
        target_year=2026, target_month=12, shortfall_days=3,
        request_status="APPROVED", requested_by=uuid.uuid4(),
    )
    db_session.add(req)
    await db_session.flush()
    out = await fresh_start_service.start_fresh(
        db_session, branch_id=BR, year=2026, month=12, reason="go-live",
        user_id=USER, ip=None,
    )
    assert out["requests_cancelled"] == 1
    assert req.request_status == "CANCELLED"


async def test_fresh_start_refused_when_start_month_closed(db_session, seed_data):
    short, _ = await _trial_november(db_session)
    await _month(db_session, 2026, 12, 26)
    await payroll_service.close_month(db_session, branch_id=BR, year=2026, month=12, user_id=USER)
    preview = await fresh_start_service.preview(db_session, branch_id=BR, year=2026, month=12)
    assert preview["blocked_by"] == ["Dec 2026"]
    with pytest.raises(HTTPException) as exc:
        await fresh_start_service.start_fresh(
            db_session, branch_id=BR, year=2026, month=12, reason="go-live",
            user_id=USER, ip=None,
        )
    assert exc.value.status_code == 409


async def test_fresh_start_needs_reason(db_session, seed_data):
    with pytest.raises(HTTPException) as exc:
        await fresh_start_service.start_fresh(
            db_session, branch_id=BR, year=2026, month=12, reason="  ",
            user_id=USER, ip=None,
        )
    assert exc.value.status_code == 422
