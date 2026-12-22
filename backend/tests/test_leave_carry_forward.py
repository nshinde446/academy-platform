"""Leave carry-forward + Opening Balance (DOC-20261221 §1, migration 0085).

Total Available = Carry-Forward + Current Month Leave (+ holidays worked)
Remaining       = Total Available − Leave Taken → next month's Carry-Forward

Client decisions: holiday work adds (point 1), no cap / no expiry (point 2),
the balance can go negative (point 3), and an Opening Balance edit changes
only months whose payroll is not closed (point 4).
"""

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import StaffDailyAttendance
from app.modules.lectures.models.lecture_models import Holiday
from app.modules.payroll.models.payroll_models import PayrollMonthSettings
from app.modules.payroll.services import month_service
from app.modules.staff.models.staff_models import Department, Staff
from app.modules.teacher.models.teacher_models import StaffLeaveMonthBalance, TeacherLeave
from app.modules.teacher_portal.services import leave_settings_service, wof_service

BRANCH = uuid.UUID("00000000-0000-0000-0000-000000000001")
ADMIN = uuid.UUID("00000000-0000-0000-0000-000000000100")
IST = timezone(timedelta(hours=5, minutes=30))
NOV, DEC = (2026, 11), (2026, 12)


async def _staff(db: AsyncSession, emp: str) -> Staff:
    d = Department(branch_id=BRANCH, name=f"D-{emp}", id_range_start=98000, id_range_end=98999)
    db.add(d)
    await db.flush()
    s = Staff(branch_id=BRANCH, emp_code=emp, first_name="Meera", last_name="Joshi",
              department_id=d.id, weekly_off_days="", staff_type="NON_TEACHING")
    db.add(s)
    await db.commit()
    return s


def _day(s: Staff, d: date, status: str = "PRESENT") -> StaffDailyAttendance:
    return StaffDailyAttendance(
        staff_id=s.id, branch_id=BRANCH, attendance_date=d, day_status=status,
        signoff="COMPLETE", source="BIOMETRIC",
        first_in=datetime(d.year, d.month, d.day, 8, 0, tzinfo=IST).astimezone(timezone.utc),
    )


def _month(ym, required: float, lifecycle: str = "OPEN") -> PayrollMonthSettings:
    return PayrollMonthSettings(branch_id=BRANCH, year=ym[0], month=ym[1],
                                required_days=required, lifecycle=lifecycle)


async def _november(db: AsyncSession, s: Staff) -> None:
    """The document's November: 30 days, Required 24 → 6 allotted; 4 days of
    leave (absent 3–6); 2 holidays (15, 16) that the staff member worked."""
    db.add(_month(NOV, 24))
    for n in (15, 16):
        db.add(Holiday(branch_id=BRANCH, holiday_date=date(2026, 11, n), name="Holiday"))
    for n in range(1, 31):
        if n not in (3, 4, 5, 6):
            db.add(_day(s, date(2026, 11, n)))
    await db.commit()


async def _opening(db: AsyncSession, s: Staff, value: float) -> None:
    await leave_settings_service.set_wof_opening(
        db, branch_id=BRANCH, staff_id=s.id, opening_balance=value,
        as_of_date=date(2026, 10, 31), user_id=ADMIN)
    await db.commit()


def _summary(row: dict) -> tuple:
    return (row["carry_forward"], row["current_month"], row["worked_off_days"],
            row["total_available"], row["taken"], row["remaining"])


async def test_worked_example_with_holiday_work_added(db_session: AsyncSession, seed_data):
    """§1.3 with point 1 = add: November 0 + 6 + 2 − 4 = 4. December (31 days,
    Required 25 → 6) after 4 days of leave: 4 + 6 − 4 = 6, shown as §1.4."""
    s = await _staff(db_session, "98001")
    await _opening(db_session, s, 0)
    await _november(db_session, s)
    db_session.add(_month(DEC, 25))
    for n in range(1, 22):
        if n not in (8, 9, 10, 11):
            db_session.add(_day(s, date(2026, 12, n)))
    await db_session.commit()

    bal = await wof_service.balance(db_session, s, today=date(2026, 12, 22))
    nov, dec = bal["months"]
    assert _summary(nov) == (0, 6, 2, 8, 4, 4)
    assert _summary(dec) == (4, 6, 0, 10, 4, 6)
    assert bal["remaining"] == bal["balance"] == 6 and bal["opening"] == 0


async def test_goes_negative_and_carries(db_session: AsyncSession, seed_data):
    """Point 3: taking more than the balance leaves a negative balance, which is
    carried into the next month. Point 2: no cap — a big balance carries whole."""
    s = await _staff(db_session, "98002")
    await _opening(db_session, s, 1)
    db_session.add(_month(NOV, 24))
    for n in range(1, 31):
        if n > 9:  # absent 1–9 = 9 days taken
            db_session.add(_day(s, date(2026, 11, n)))
    await db_session.commit()
    nov = (await wof_service.balance(db_session, s, today=date(2026, 12, 1)))["months"][0]
    assert nov["remaining"] == 1 + 6 - 9 == -2

    await _opening(db_session, s, 40)
    bal = await wof_service.balance(db_session, s, today=date(2026, 12, 1))
    assert bal["months"][0]["remaining"] == 37 and bal["carry_forward"] == 37


async def test_own_quota_leave_and_half_days(db_session: AsyncSession, seed_data):
    """Approved Casual / Sick / Paid / LWP days come out of their own quota, not
    this balance; a half day counts 0.5."""
    s = await _staff(db_session, "98003")
    await _opening(db_session, s, 0)
    db_session.add(_month(NOV, 24))
    for n in range(1, 31):
        if n in (3, 4):
            continue  # 3 = casual leave (approved), 4 = plain absence
        db_session.add(_day(s, date(2026, 11, n), "HALF_DAY" if n == 5 else "PRESENT"))
    db_session.add(TeacherLeave(
        staff_id=s.id, branch_id=BRANCH, start_date=date(2026, 11, 3),
        end_date=date(2026, 11, 3), leave_type="casual", approval_status="approved",
        half_day=False))
    await db_session.commit()
    nov = (await wof_service.balance(db_session, s, today=date(2026, 12, 1)))["months"][0]
    assert nov["taken"] == 1.5  # 4th + half of the 5th; the casual day is not counted


async def test_no_opening_starts_at_first_set_up_month(db_session: AsyncSession, seed_data):
    s = await _staff(db_session, "98004")
    assert await wof_service.balance(db_session, s, today=date(2026, 12, 1)) is None
    db_session.add(_month(NOV, 24))
    await db_session.commit()
    bal = await wof_service.balance(db_session, s, today=date(2026, 11, 1))
    assert bal["opening"] is None and bal["carry_forward"] == 0 and bal["current_month"] == 6


async def test_closed_month_is_frozen_and_reopen_recalculates(db_session: AsyncSession, seed_data):
    """Point 4: once November's payroll is closed, editing the Opening Balance
    changes only months still open. Reopening November makes it live again."""
    s = await _staff(db_session, "98005")
    await _opening(db_session, s, 0)
    await _november(db_session, s)
    nov_settings = (await db_session.execute(select(PayrollMonthSettings).where(
        PayrollMonthSettings.year == 2026, PayrollMonthSettings.month == 11))).scalar_one()
    nov_settings.lifecycle = "CLOSED"
    await db_session.commit()
    assert await wof_service.freeze_month(db_session, branch_id=BRANCH, year=2026, month=11) >= 1
    await db_session.commit()

    await _opening(db_session, s, 10)  # edited after November closed
    bal = await wof_service.balance(db_session, s, today=date(2026, 12, 2))
    nov, dec = bal["months"]
    assert nov["frozen"] is True and nov["remaining"] == 4  # unchanged
    assert dec["carry_forward"] == 4

    await month_service.change_lifecycle(
        db_session, branch_id=BRANCH, year=2026, month=11, verb="reopen",
        reason="Opening balance corrected", user_id=ADMIN, ip=None)
    await db_session.commit()
    rows = (await db_session.execute(select(StaffLeaveMonthBalance).where(
        StaffLeaveMonthBalance.staff_id == s.id,
        StaffLeaveMonthBalance.is_deleted == False))).scalars().all()  # noqa: E712
    assert rows == []
    nov = (await wof_service.balance(db_session, s, today=date(2026, 12, 2)))["months"][0]
    assert nov["frozen"] is False and nov["carry_forward"] == 10 and nov["remaining"] == 14


async def test_admin_list_shows_summary(db_session: AsyncSession, seed_data):
    s = await _staff(db_session, "98006")
    await _opening(db_session, s, 2)
    rows = await leave_settings_service.list_wof(db_session, BRANCH)
    mine = next(r for r in rows if r["emp_code"] == "98006")
    assert mine["opening_balance"] == 2
    assert mine["carry_forward"] is not None and mine["current_balance"] is not None
    name, data, ctype = await leave_settings_service.wof_report(
        db_session, branch_id=BRANCH, fmt="xlsx")
    assert name == "Leave_Balance_Report.xlsx" and data[:2] == b"PK"
