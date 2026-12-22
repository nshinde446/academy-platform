"""Feature Specification DOC-20261212 (Staff, Teacher Portal and Rank List).

§1 Late Fine Report column "First Lecture Time" · §2 WOF/LEAVE leave type ·
§3 automatic WOF marking from Month Setup · §5 teacher First Lecture Time ·
§6 automatic star deductions (detection). §4 lives in
test_staff_late_intimation.py, §7 in test_test_portal_ranklist.py.
"""

import io
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import (
    StaffDailyAttendance,
    StaffFirstLectureSetting,
)
from app.modules.attendance.services import staff_daily_service
from app.modules.attendance.services import staff_late_fine_service
from app.modules.attendance.services import staff_policy_service as pol
from app.modules.attendance.services import staff_report_service as rpt
from app.modules.attendance.services import staff_wof_service as wof
from app.modules.payroll.models.payroll_models import PayrollMonthSettings
from app.modules.staff.models.staff_models import Department, Staff
from app.modules.teacher.models.teacher_models import TeacherLeave
from app.modules.teacher_portal.services import assessment_catalog as cat
from app.modules.teacher_portal.services import first_lecture_service as fls
from app.modules.teacher_portal.services import leave_service, portal_service, star_rules

BRANCH = uuid.UUID("00000000-0000-0000-0000-000000000001")
ADMIN = uuid.UUID("00000000-0000-0000-0000-000000000100")
IST = timezone(timedelta(hours=5, minutes=30))
TZ = "Asia/Kolkata"


def _ist(d: date, h: int, m: int) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, tzinfo=IST).astimezone(timezone.utc)


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(IST).date()


async def _staff(db: AsyncSession, emp: str, *, teaching=False, lo=96000) -> Staff:
    d = Department(branch_id=BRANCH, name=f"D-{emp}", id_range_start=lo, id_range_end=lo + 999)
    db.add(d)
    await db.flush()
    s = Staff(branch_id=BRANCH, emp_code=emp, first_name="Asha", last_name="Rao",
              department_id=d.id, weekly_off_days="",
              staff_type=pol.TEACHING if teaching else pol.NON_TEACHING)
    db.add(s)
    await db.commit()
    return s


def _present(s: Staff, d: date) -> StaffDailyAttendance:
    return StaffDailyAttendance(
        staff_id=s.id, branch_id=BRANCH, attendance_date=d, first_in=_ist(d, 8, 0),
        last_out=_ist(d, 17, 0), day_status="PRESENT", signoff="COMPLETE",
        source="BIOMETRIC", work_minutes=540)


# ── §3 automatic WOF marking ─────────────────────────────────────────────────


def test_mark_month_first_absences_become_wof():
    # 30-day month, required 24 → 6 WOF; 8 absences → first 6 WOF, last 2 Absent.
    status = {date(2026, 11, d): "PRESENT" for d in range(1, 31)}
    absent = [3, 5, 8, 9, 14, 20, 22, 27]
    for d in absent:
        status.pop(date(2026, 11, d))
    marked = wof.mark_month(
        year=2026, month=11, upto=date(2026, 11, 30), allowed=wof.allowance(30, 24, 0),
        weekly_off=set(), holidays=set(), status_by_day=status)
    assert marked == [date(2026, 11, d) for d in absent[:6]]
    # Holidays are not absences; fixed weekly offs use the allowance first.
    marked = wof.mark_month(
        year=2026, month=11, upto=date(2026, 11, 30), allowed=wof.allowance(30, 24, 4),
        weekly_off={6}, holidays={date(2026, 11, 3)}, status_by_day=status)
    assert marked == [date(2026, 11, 5), date(2026, 11, 9)]  # 8th is a Sunday
    assert wof.allowance(30, 24.5, 0) == 5 and wof.allowance(30, 31, 0) == 0


async def test_wof_marked_in_reports_portal_and_register(db_session: AsyncSession, seed_data):
    from openpyxl import load_workbook

    s = await _staff(db_session, "96001")
    absent = {3, 5, 8, 9, 14, 20, 22, 27}
    for d in range(1, 31):
        if d not in absent:
            db_session.add(_present(s, date(2026, 11, d)))
    db_session.add(PayrollMonthSettings(branch_id=BRANCH, year=2026, month=11,
                                        required_days=24, lifecycle="OPEN"))
    await db_session.commit()

    marked = await wof.wof_dates(db_session, branch_id=BRANCH, staff=[s],
                                 start=date(2026, 11, 10), end=date(2026, 11, 30))
    # Window starts mid-month, but the order still counts from the 1st.
    assert sorted(marked[s.id]) == [date(2026, 11, 14), date(2026, 11, 20)]

    _, data, _ = await rpt.generate_datewise(
        db_session, branch_id=BRANCH, department_ids=None, staff_ids=[s.id],
        start=date(2026, 11, 1), end=date(2026, 11, 30), fmt="xlsx")
    rows = list(load_workbook(io.BytesIO(data)).active.iter_rows(values_only=True))
    row = next(r for r in rows if r[0] == "96001")
    days = list(row[2:32])
    assert days.count("WOF") == 6 and days.count("A") == 2
    assert days[2] == "WOF" and days[21] == "A" and days[26] == "A"

    att = await portal_service.attendance(db_session, s.id, date(2026, 11, 1), date(2026, 11, 30))
    assert att["summary"]["wof"] == 6 and att["summary"]["absent"] == 2
    summ = await portal_service.month_summary(db_session, s.id, 2026, 11)
    assert summ["wof_days"] == 6 and summ["absent_days"] == 2

    reg = await staff_daily_service.day_register(db_session, branch_id=BRANCH,
                                                 day=date(2026, 11, 3))
    assert next(x for x in reg if x["emp_code"] == "96001")["status"] == "WOF"
    reg = await staff_daily_service.day_register(db_session, branch_id=BRANCH,
                                                 day=date(2026, 11, 27))
    assert next(x for x in reg if x["emp_code"] == "96001")["status"] == "ABSENT"

    # The Absent list report leaves the WOF days out.
    _, data, _ = await rpt.generate(
        db_session, branch_id=BRANCH, kind="absent", frequency="monthly",
        department_ids=None, staff_ids=[s.id], start=date(2026, 11, 1),
        end=date(2026, 11, 30), fmt="xlsx")
    vals = [r[0] for r in load_workbook(io.BytesIO(data)).active.iter_rows(values_only=True)]
    assert "2026-11-22" in vals and "2026-11-27" in vals and "2026-11-03" not in vals


async def test_no_month_setup_marks_nothing(db_session: AsyncSession, seed_data):
    s = await _staff(db_session, "96002")
    marked = await wof.wof_dates(db_session, branch_id=BRANCH, staff=[s],
                                 start=date(2026, 10, 1), end=date(2026, 10, 31))
    assert marked[s.id] == set()


# ── §2 WOF/LEAVE ─────────────────────────────────────────────────────────────


async def test_wof_leave_type_and_month_allowance(db_session: AsyncSession, seed_data):
    s = await _staff(db_session, "96003")
    today = _today()
    db_session.add(PayrollMonthSettings(
        branch_id=BRANCH, year=today.year, month=today.month,
        required_days=float(__import__("calendar").monthrange(today.year, today.month)[1] - 2),
        lifecycle="OPEN"))
    for n in range(1, today.day):  # present every day so far → nothing used yet
        db_session.add(_present(s, date(today.year, today.month, n)))
    await db_session.commit()

    bal = await leave_service.balance(db_session, s.id, today.year)
    assert "wof" in [t["leave_type"] for t in bal["types"]]
    wm = bal["wof_month"]
    assert wm["set_up"] is True and wm["current_month"] == 2 and wm["remaining"] == 2

    start = today + timedelta(days=1)
    if (start + timedelta(days=2)).month != today.month:
        pytest.skip("needs three more days in the running month")
    with pytest.raises(HTTPException) as e:
        await leave_service.apply_leave(
            db_session, staff_id=s.id, user_id=ADMIN, leave_type="wof",
            start_date=start, end_date=start + timedelta(days=2), half_day=False,
            reason="weekly off")
    assert e.value.status_code == 422 and "WOF left" in e.value.detail
    row = await leave_service.apply_leave(
        db_session, staff_id=s.id, user_id=ADMIN, leave_type="wof",
        start_date=start, end_date=start, half_day=False, reason="weekly off")
    assert row["leave_type"] == "wof"
    wm = (await leave_service.balance(db_session, s.id, today.year))["wof_month"]
    assert wm["planned"] == 1.0 and wm["left"] == 1.0


# ── §5 teacher First Lecture Time + §1 report column ─────────────────────────


def test_engine_judges_teacher_on_their_own_first_lecture_time():
    day = date(2026, 12, 7)
    base = dict(day=day, tz_name=TZ, staff_type=pol.TEACHING,
                shift=pol.AppliedShift(False, "08:00", "17:00", None, "PATTERN"),
                last_out=_ist(day, 17, 0), is_holiday=False, policy=pol.Policy(),
                slabs=[], first_lecture=pol.FirstLecture(
                    scheduled_start=_ist(day, 8, 0), actual_start=None, missed=False))
    # Regular 8:00 but the teacher set 10:00 for the day → 9:55 is on time.
    ev = pol.evaluate(first_in=_ist(day, 9, 55), set_first_lecture=_ist(day, 10, 0), **base)
    assert ev.late_minutes == 0 and pol.LECTURE_SET in ev.flags and pol.LATE not in ev.flags
    ev = pol.evaluate(first_in=_ist(day, 10, 5), set_first_lecture=_ist(day, 10, 0), **base)
    assert ev.late_minutes == 5 and pol.LATE in ev.flags
    assert ev.reference_at == _ist(day, 10, 0)


async def test_teacher_sets_first_lecture_time(db_session: AsyncSession, seed_data):
    teacher = await _staff(db_session, "96004", teaching=True)
    office = await _staff(db_session, "96005", lo=97000)
    tomorrow = _today() + timedelta(days=1)

    with pytest.raises(HTTPException) as e:
        await fls.set_time(db_session, staff_id=office.id, user_id=ADMIN, day=tomorrow,
                           first_lecture_time="10:00")
    assert e.value.status_code == 403  # teaching staff only
    with pytest.raises(HTTPException) as e:
        await fls.set_time(db_session, staff_id=teacher.id, user_id=ADMIN,
                           day=_today() - timedelta(days=1), first_lecture_time="10:00")
    assert e.value.status_code == 422  # past day

    row = await fls.set_time(db_session, staff_id=teacher.id, user_id=ADMIN, day=tomorrow,
                             first_lecture_time="10.00", reason="Batch shifted")
    assert row["set_time"] == "10:00" and row["effective_time"] == "10:00"
    assert row["can_change"] is True
    days = await fls.my_days(db_session, staff_id=teacher.id)
    assert next(d for d in days["upcoming"] if d["date"] == tomorrow.isoformat())["set_time"] == "10:00"

    ctx = await pol.PolicyContext.load(db_session, branch_id=BRANCH, staff=[teacher],
                                       start=tomorrow, end=tomorrow, tz_name=TZ,
                                       with_punches=False)
    assert ctx.set_first_lecture(teacher, tomorrow) == _ist(tomorrow, 10, 0)

    out = await fls.clear(db_session, staff_id=teacher.id, user_id=ADMIN, day=tomorrow)
    assert out["set_time"] is None

    # Today, once the day's first lecture time has passed, it is locked.
    db_session.add(StaffFirstLectureSetting(
        branch_id=BRANCH, staff_id=teacher.id, lecture_date=_today(),
        first_lecture_time="00:00", set_at=datetime.now(timezone.utc)))
    await db_session.commit()
    if datetime.now(timezone.utc).astimezone(IST).strftime("%H:%M") > "00:00":
        with pytest.raises(HTTPException) as e:
            await fls.set_time(db_session, staff_id=teacher.id, user_id=ADMIN, day=_today(),
                               first_lecture_time="23:59")
        assert e.value.status_code == 409


async def test_late_fine_report_column_names(db_session: AsyncSession, seed_data):
    from openpyxl import load_workbook

    day = _today() - timedelta(days=2)
    for emp, teaching, want, lo in (("96006", True, "First Lecture Time", 96000),
                                    ("96007", False, "Shift Start Time", 97000)):
        s = await _staff(db_session, emp, teaching=teaching, lo=lo)
        db_session.add(_present(s, day))
        await db_session.commit()
        _, data, _ = await staff_late_fine_service.generate(
            db_session, branch_id=BRANCH, staff_id=s.id, start=day, end=day, fmt="xlsx")
        ws = load_workbook(io.BytesIO(data)).active
        assert ws.cell(row=6, column=2).value == want
        vals = {str(c.value) for row in ws.iter_rows() for c in row if c.value}
        assert "Reference Time" not in vals


# ── §6 automatic star rules ──────────────────────────────────────────────────


def test_item_stars():
    assert star_rules.item_stars(1, "3") == 3
    assert star_rules.item_stars(2, "8+") == 16
    assert star_rules.item_stars(5, "Yes") == 5 and star_rules.item_stars(5, "No") == 0
    assert star_rules.item_stars(1, "Done") == 1 and star_rules.item_stars(1, "Partially Done") == 0.5
    assert star_rules.item_stars(-2, "1") == -2
    assert star_rules.item_stars(None, "3") == 0


async def test_detect_informed_vs_uninformed_leave(db_session: AsyncSession, seed_data):
    s = await _staff(db_session, "96008", teaching=True)
    day = date(2026, 11, 18)
    informed = TeacherLeave(
        staff_id=s.id, branch_id=BRANCH, start_date=day, end_date=day,
        approval_status="approved", leave_type="casual", half_day=False)
    db_session.add(informed)
    await db_session.flush()
    informed.created_at = _ist(day - timedelta(days=1), 20, 30)  # 8:30 PM the evening before
    await db_session.commit()
    got = await star_rules.detect(db_session, staff=s, day=day)
    assert got[cat.AUTO_INFORMED_LEAVE] == 1 and got[cat.AUTO_UNINFORMED_LEAVE] == 0

    informed.created_at = _ist(day - timedelta(days=1), 21, 30)  # after 9 PM
    await db_session.commit()
    got = await star_rules.detect(db_session, staff=s, day=day)
    assert got[cat.AUTO_UNINFORMED_LEAVE] == 1 and got[cat.AUTO_INFORMED_LEAVE] == 0

    # A WOF/LEAVE is a weekly off, not a leave deduction.
    informed.leave_type = "wof"
    await db_session.commit()
    got = await star_rules.detect(db_session, staff=s, day=day)
    assert sum(got.values()) == 0


async def test_detect_no_punch_out(db_session: AsyncSession, seed_data):
    s = await _staff(db_session, "96009", teaching=True)
    day = date(2026, 11, 19)
    db_session.add(StaffDailyAttendance(
        staff_id=s.id, branch_id=BRANCH, attendance_date=day, first_in=_ist(day, 8, 0),
        day_status="PRESENT", signoff="MISSING", source="BIOMETRIC"))
    await db_session.commit()
    got = await star_rules.detect(db_session, staff=s, day=day)
    assert got[cat.AUTO_NO_PUNCH] == 1


def test_catalog_names_fit_their_columns():
    """item_name is String(80) and category name String(80); SQLite doesn't
    enforce lengths but Postgres does, so check here."""
    for cat_name, _, items in cat.DEFAULT_CATALOG:
        assert len(cat_name) <= 80
        for it in items:
            assert len(it.name) <= 80, it.name
            assert it.auto_key is None or len(it.auto_key) <= 30
