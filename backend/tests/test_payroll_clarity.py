"""Payroll clarity pass: plain statuses + explanations, pre-close checks,
suggested required days, go-live (practice months), staff month detail and
the payslip statement."""

import uuid
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import StaffDailyAttendance
from app.modules.payroll.models.payroll_models import (
    PayrollMonthHoliday,
    PayrollMonthSettings,
)
from app.modules.payroll.services import (
    config_service,
    explain_service as ex,
    export_service,
    fresh_start_service,
    month_service,
    payroll_service,
    report_service,
)
from app.modules.staff.models.staff_models import Department, Staff

BR = uuid.UUID("00000000-0000-0000-0000-000000000001")
USER = uuid.UUID("00000000-0000-0000-0000-000000000100")


async def _staff(db: AsyncSession, code: str, first: str = "Asha") -> Staff:
    dept = (await db.execute(select(Department).where(Department.branch_id == BR))).scalars().first()
    if dept is None:
        dept = Department(branch_id=BR, name="MSA", id_range_start=91000, id_range_end=91999)
        db.add(dept)
        await db.flush()
    s = Staff(branch_id=BR, emp_code=code, first_name=first, last_name="R", department_id=dept.id)
    db.add(s)
    await db.flush()
    return s


async def _month(db: AsyncSession, y: int, m: int, req: float) -> None:
    db.add(PayrollMonthSettings(branch_id=BR, year=y, month=m, required_days=req, lifecycle="OPEN"))
    await db.flush()


async def _present(db: AsyncSession, s: Staff, y: int, m: int, n: int) -> None:
    for d in range(1, n + 1):
        db.add(StaffDailyAttendance(
            branch_id=BR, staff_id=s.id, attendance_date=date(y, m, d),
            day_status="PRESENT", signoff="COMPLETE", source="BIOMETRIC",
        ))
    await db.flush()


async def _off_day(db: AsyncSession) -> None:
    await config_service.set_values(
        db, {"carry_forward_cap": 0, "allow_negative_balance": True}, user_id=USER
    )


def _row(**kw):
    base = dict(required_days=26, effective_required=26, present_days=26, half_days=0,
                paid_leave_days=0, net_days=0, balance_in=0, balance_out=0,
                uncovered_days=0, deferred_days=0, late_fine_total=0)
    base.update(kw)
    return base


# ── status + explanation ─────────────────────────────────────────────────────

@pytest.mark.parametrize("kw,code,label", [
    (dict(), ex.ON_TARGET, "Complete"),
    (dict(present_days=28, net_days=2, balance_out=2), ex.EXTRA, "2 days extra, banked"),
    (dict(present_days=25, net_days=-1, balance_in=3, balance_out=2), ex.SHORT_COVERED,
     "1 day short, covered by banked days"),
    (dict(present_days=1, net_days=-25, balance_out=-25), ex.SHORT_OWED,
     "25 days short, owes 25 days"),
    (dict(present_days=20, net_days=-6, uncovered_days=6), ex.SHORT_UNPAID, "6 days unpaid"),
    (dict(present_days=0, net_days=-26, balance_out=-26), ex.NO_ATTENDANCE, "No attendance recorded"),
    (dict(required_days=0, effective_required=0, present_days=0), ex.NO_SETUP, "Month not set up"),
    # Punches before the month is created must not read as "extra, banked".
    (dict(required_days=0, effective_required=0, present_days=1, net_days=1, balance_out=1),
     ex.NO_SETUP, "Month not set up"),
])
def test_status_labels(kw, code, label):
    assert ex.status(_row(**kw)) == (code, label)


def test_explanation_traces_the_minus_35_case():
    lines = ex.explain(
        _row(required_days=36, effective_required=36, present_days=1, net_days=-35, balance_out=-35),
        2026, 11,
    )
    assert lines[0] == "Required: 36 days."
    assert lines[1] == "Worked: 1 day."
    assert lines[2] == "Result: 35 days short."
    assert "Banked days at the end: 0 − 35 = -35." in lines
    assert any("owed" in x for x in lines)


def test_explanation_for_month_not_set_up():
    lines = ex.explain(
        _row(required_days=0, effective_required=0, present_days=1, net_days=1, balance_out=1),
        2026, 12,
    )
    assert lines[0].startswith("This month is not set up yet")
    assert lines[1] == "Worked so far: 1 day."


async def test_report_rows_carry_status_and_explanation(db_session, seed_data):
    await _off_day(db_session)
    s = await _staff(db_session, "91000")
    await _month(db_session, 2026, 11, 26)
    await _present(db_session, s, 2026, 11, 27)
    rep = await report_service.monthly_report(db_session, branch_id=BR, year=2026, month=11)
    r = rep["rows"][0]
    assert r["status_code"] == ex.EXTRA and r["status_tone"] == "good"
    assert r["explanation"][1] == "Worked: 27 days."
    assert rep["totals"]["needs_attention"] == 0


# ── suggested required days ──────────────────────────────────────────────────

async def test_calendar_suggests_required_days(db_session, seed_data):
    await _month(db_session, 2026, 12, 26)
    # Dec 2026: 31 days, 4 Sundays → 27. Christmas (Fri) is shown but NOT
    # subtracted: the engine already credits it (or reduces required by it).
    db_session.add(PayrollMonthHoliday(
        branch_id=BR, year=2026, month=12, holiday_date=date(2026, 12, 25),
        title="Christmas", kind="HOLIDAY", credit_days=1,
    ))
    await db_session.flush()
    cal = (await month_service.get_month(db_session, BR, 2026, 12))["calendar"]
    assert cal == {
        "days_in_month": 31, "weekly_offs": 4, "weekly_off_names": ["Sunday"],
        "holidays": 1, "suggested_required": 27.0,
    }


# ── month still running: progress, not whole-month shortfall ─────────────────

async def test_running_month_is_judged_on_progress(db_session, seed_data):
    await _off_day(db_session)
    keeping_up = await _staff(db_session, "91000", "Abhishek")
    behind = await _staff(db_session, "91001", "Bina")
    absent = await _staff(db_session, "91002", "Chetan")
    await _month(db_session, 2026, 12, 27)
    # Today = Mon 7 Dec → "so far" runs to Sun 6 Dec: Tue 1–Sat 5 = 5 working days.
    await _present(db_session, keeping_up, 2026, 12, 5)
    await _present(db_session, behind, 2026, 12, 2)
    rep = await report_service.monthly_report(
        db_session, branch_id=BR, year=2026, month=12, today=date(2026, 12, 7),
    )
    assert rep["in_progress"] is True and rep["as_of"] == date(2026, 12, 6)
    by = {r["emp_code"]: r for r in rep["rows"]}

    r = by["91000"]
    assert r["expected_so_far"] == 5.0          # 27 × 5/27 working days
    assert r["credited_so_far"] == 5.0
    assert (r["status_code"], r["status_label"]) == (ex.ON_TRACK, "On track")
    assert r["explanation"][0].startswith("This month is still running. Figures are up to 6 Dec")
    assert "Still needed: 22 days in the 22 working days left." in r["explanation"]
    # Whole-month figures are still there, untouched, for when it ends.
    assert r["net_days"] == -22.0

    assert by["91001"]["status_label"] == "Behind by 3 days so far"
    assert by["91001"]["status_tone"] == "warn"
    assert by["91002"]["status_code"] == ex.NO_ATTENDANCE_YET
    assert rep["totals"]["needs_attention"] == 2


async def test_running_month_counts_passed_holidays_and_slack(db_session, seed_data):
    await _off_day(db_session)
    s = await _staff(db_session, "91000")
    await _month(db_session, 2026, 12, 27)
    db_session.add(PayrollMonthHoliday(
        branch_id=BR, year=2026, month=12, holiday_date=date(2026, 12, 4),
        title="Local holiday", kind="HOLIDAY", credit_days=1,
    ))
    await db_session.flush()
    await _present(db_session, s, 2026, 12, 3)      # 1–3 Dec, 4th is the holiday
    rep = await report_service.monthly_report(
        db_session, branch_id=BR, year=2026, month=12, today=date(2026, 12, 7),
    )
    r = rep["rows"][0]
    assert r["credited_so_far"] == 4.0              # 3 worked + 1 passed holiday
    # One day behind (5 expected) is within slack: a missed punch isn't a flag.
    assert r["status_label"] == "On track"


async def test_first_day_and_finished_month(db_session, seed_data):
    await _off_day(db_session)
    s = await _staff(db_session, "91000")
    await _month(db_session, 2026, 12, 27)
    await _present(db_session, s, 2026, 12, 1)
    first = await report_service.monthly_report(
        db_session, branch_id=BR, year=2026, month=12, today=date(2026, 12, 1),
    )
    assert first["rows"][0]["status_label"] == "Month just started"
    # Once the month is over, the normal whole-month wording comes back.
    over = await report_service.monthly_report(
        db_session, branch_id=BR, year=2026, month=12, today=date(2027, 1, 1),
    )
    assert over["in_progress"] is False
    assert over["rows"][0]["status_label"] == "26 days short, owes 26 days"


# ── pre-close checks ─────────────────────────────────────────────────────────

async def test_checks_flag_bad_setup_and_low_attendance(db_session, seed_data):
    a = await _staff(db_session, "91000", "Abhishek")
    b = await _staff(db_session, "91001", "Bina")
    await _month(db_session, 2026, 11, 36)
    await _present(db_session, a, 2026, 11, 1)
    await _present(db_session, b, 2026, 11, 26)
    res = await month_service.checks(db_session, BR, 2026, 11, today=date(2026, 12, 1))
    codes = {i["code"]: i for i in res["items"]}
    assert res["can_close"] is False
    assert codes["required_too_high"]["level"] == "error"
    assert "Abhishek" in codes["low_attendance"]["message"]
    assert res["low_attendance"] == 1
    assert "month_not_over" not in codes


async def test_checks_block_closing_with_no_attendance(db_session, seed_data):
    await _staff(db_session, "91000")
    await _month(db_session, 2026, 11, 26)
    res = await month_service.checks(db_session, BR, 2026, 11, today=date(2026, 12, 1))
    assert res["can_close"] is False
    assert any(i["code"] == "no_attendance" for i in res["items"])
    with pytest.raises(HTTPException) as exc:
        await month_service.change_lifecycle(
            db_session, branch_id=BR, year=2026, month=11, verb="close",
            reason=None, user_id=USER, ip=None,
        )
    assert exc.value.status_code == 422


async def test_checks_warn_when_month_not_over(db_session, seed_data):
    s = await _staff(db_session, "91000")
    await _month(db_session, 2026, 12, 26)
    await _present(db_session, s, 2026, 12, 1)
    res = await month_service.checks(db_session, BR, 2026, 12, today=date(2026, 12, 1))
    assert any(i["code"] == "month_not_over" and i["level"] == "warning" for i in res["items"])


# ── go-live: practice months ─────────────────────────────────────────────────

async def test_fresh_start_sets_go_live_and_earlier_months_are_practice(db_session, seed_data):
    await _off_day(db_session)
    s = await _staff(db_session, "91000")
    await fresh_start_service.start_fresh(
        db_session, branch_id=BR, year=2026, month=12, reason="go-live", user_id=USER, ip=None,
    )
    assert await config_service.start_month(db_session) == (2026, 12)

    # November can still be set up and previewed as a practice run…
    await _month(db_session, 2026, 11, 26)
    await _present(db_session, s, 2026, 11, 26)
    rep = await report_service.monthly_report(db_session, branch_id=BR, year=2026, month=11)
    assert rep["practice"] is True and rep["payroll_start"] == "December 2026"
    assert (await month_service.get_month(db_session, BR, 2026, 11))["practice"] is True
    # …but never finalised, so it can't feed the balance.
    with pytest.raises(HTTPException) as exc:
        await month_service.change_lifecycle(
            db_session, branch_id=BR, year=2026, month=11, verb="close",
            reason=None, user_id=USER, ip=None,
        )
    assert "go-live" in exc.value.detail


# ── staff page + payslip ─────────────────────────────────────────────────────

async def test_staff_month_detail_and_history(db_session, seed_data):
    await _off_day(db_session)
    s = await _staff(db_session, "91000")
    await _month(db_session, 2026, 11, 26)
    await _present(db_session, s, 2026, 11, 24)
    await payroll_service.close_month(db_session, branch_id=BR, year=2026, month=11, user_id=USER)

    d = await report_service.staff_month_detail(
        db_session, branch_id=BR, staff_id=s.id, year=2026, month=11,
    )
    assert d["row"]["status_label"] == "2 days short, owes 2 days"
    kinds = [x["kind"] for x in d["days"]]
    assert len(kinds) == 30 and kinds[0] == "present"
    assert kinds[28] == "weekly_off"  # Sun 29 Nov 2026

    led = await report_service.staff_ledger(db_session, branch_id=BR, staff_id=s.id)
    assert led["months"][0]["summary"] == (
        "Worked 24 of 26 days: 2 days short, owes 2 days. Banked days now -2."
    )
    assert led["rows"][0]["description"].startswith("Short days taken from the bank")


def test_payslip_html_has_figures_and_explanation():
    row = ex.annotate(dict(
        _row(present_days=24, net_days=-2, balance_out=-2),
        emp_code="91000", name="Asha R", department="MSA",
    ), 2026, 11)
    html = export_service._payslip_html(
        "Academy", "November 2026", {"row": row, "lifecycle": "OPEN"}, "gen",
    )
    assert "Monthly Attendance Statement" in html
    assert "Draft" in html
    assert "2 days short, owes 2 days" in html
    assert "Worked: 24 days." in html


# ── progress counts stop at as_of; mid-month low-attendance check ───────────

async def test_todays_punches_do_not_count_toward_progress(db_session, seed_data):
    """Expected runs to yesterday, so today's punch must not make everyone
    look a day ahead (prod 2 Dec: all staff read "Ahead by 1 day")."""
    await _off_day(db_session)
    s = await _staff(db_session, "91000")
    await _month(db_session, 2026, 12, 27)
    await _present(db_session, s, 2026, 12, 7)       # 1–7 Dec, today = 7 Dec
    db_session.add(StaffDailyAttendance(
        branch_id=BR, staff_id=s.id, attendance_date=date(2026, 12, 8),
        day_status="HALF_DAY", signoff="COMPLETE", source="BIOMETRIC",
    ))
    await db_session.flush()
    rep = await report_service.monthly_report(
        db_session, branch_id=BR, year=2026, month=12, today=date(2026, 12, 8),
    )
    r = rep["rows"][0]
    # As of 7 Dec: Tue 1–Sat 5 + Mon 7 = 6 working days expected; Sun 6 punch
    # still counts as worked, the 8 Dec half day (today) does not.
    assert r["expected_so_far"] == 6.0
    assert r["credited_so_far"] == 7.0
    assert r["present_days"] == 7.5                  # whole-month figure untouched


async def test_checks_low_attendance_uses_progress_mid_month(db_session, seed_data):
    a = await _staff(db_session, "91000", "Abhishek")
    b = await _staff(db_session, "91001", "Bina")
    await _month(db_session, 2026, 12, 27)
    await _present(db_session, a, 2026, 12, 5)        # keeping up
    # Bina: nothing. On 2 Dec (1 working day gone) nobody is flagged yet.
    early = await month_service.checks(db_session, BR, 2026, 12, today=date(2026, 12, 2))
    assert early["low_attendance"] == 0
    # By 7 Dec (5 working days gone) only Bina is under a quarter of expected.
    res = await month_service.checks(db_session, BR, 2026, 12, today=date(2026, 12, 7))
    low = next(i for i in res["items"] if i["code"] == "low_attendance")
    assert res["low_attendance"] == 1
    assert "Bina" in low["message"] and "Abhishek" not in low["message"]
    assert "expected so far" in low["message"]
