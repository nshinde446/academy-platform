"""Staff Attendance & Late Fine FRS v1.0 — policy engine + shifts + reports +
payroll, one test per scenario in the requirement's matrix (T1–T12, N1–N10)
plus the §9 edge cases.

IST = UTC+5:30 throughout, so local 08:00 = 02:30 UTC.
"""

import io
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import (
    LateFineSlab,
    StaffAttendancePolicy,
    StaffDailyAttendance,
    StaffRawPunchLog,
    StaffShiftOverride,
    StaffShiftPattern,
)
from app.modules.attendance.services import staff_daily_service as sds
from app.modules.attendance.services import staff_exceptions_service as exc
from app.modules.attendance.services import staff_policy_service as pol
from app.modules.attendance.services import staff_shift_service as shifts
from app.modules.lectures.models.lecture_models import Holiday, Lecture
from app.modules.payroll.models.payroll_models import PayrollMonthSettings
from app.modules.payroll.services import payroll_service
from app.modules.staff.models.staff_models import Department, Staff

BRANCH = uuid.UUID("00000000-0000-0000-0000-000000000001")
TEACHER_ID = uuid.UUID("00000000-0000-0000-0000-000000000060")
AY = uuid.UUID("00000000-0000-0000-0000-000000000030")
BATCH = uuid.UUID("00000000-0000-0000-0000-000000000070")
SUBJECT = uuid.UUID("00000000-0000-0000-0000-000000000050")
ADMIN = uuid.UUID("00000000-0000-0000-0000-000000000100")
TZ = "Asia/Kolkata"
IST = timezone(timedelta(hours=5, minutes=30))

MON = date(2026, 12, 7)  # a Monday
SAT = date(2026, 12, 12)
SUN = date(2026, 12, 13)

SHIFT_8_5 = pol.AppliedShift(False, "08:00", "17:00", None, "PATTERN")
OFF = pol.AppliedShift(True, None, None, None, "PATTERN")

# The client's late-fine bands (default fine mode is "slab"): 1–5 min ₹200,
# 6–10 min ₹500, 11+ min ₹1000.
BANDS = ((1, 5, 200.0), (6, 10, 500.0), (11, None, 1000.0))


def _bands() -> list[LateFineSlab]:
    return [
        LateFineSlab(min_minutes=lo, max_minutes=hi, fine_amount=amt,
                     color_hex="#000000", label=f"{lo}+")
        for lo, hi, amt in BANDS
    ]


SLABS = _bands()


async def _seed_bands(db: AsyncSession) -> None:
    if (await db.execute(select(LateFineSlab))).first() is None:
        db.add_all(_bands())
        await db.flush()


def ist(d: date, h: int, m: int) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, tzinfo=IST).astimezone(timezone.utc)


def run(**kw) -> pol.Evaluation:
    base = dict(
        day=MON, tz_name=TZ, staff_type=pol.NON_TEACHING, shift=SHIFT_8_5,
        first_in=None, last_out=None, is_holiday=False, first_lecture=None,
        policy=pol.Policy(), slabs=SLABS,
    )
    base.update(kw)
    return pol.evaluate(**base)


def lecture(h: int, m: int, *, actual: tuple[int, int] | None = None, missed=False):
    return pol.FirstLecture(
        scheduled_start=ist(MON, h, m),
        actual_start=ist(MON, *actual) if actual else None,
        missed=missed,
    )


# ── Non-teaching (FRS §4.3 / §5.2) ───────────────────────────────────────────


def test_n1_on_or_before_shift_start_is_on_time():
    for h, m in ((7, 50), (8, 0)):
        ev = run(first_in=ist(MON, h, m), last_out=ist(MON, 17, 0))
        assert ev.flags == [] and ev.fine_amount == 0 and ev.day_status == "PRESENT"
    # §9: exactly the reference minute is on time; seconds are ignored.
    ev = run(first_in=ist(MON, 8, 0) + timedelta(seconds=59), last_out=ist(MON, 17, 0))
    assert pol.LATE not in ev.flags


def test_n2_one_minute_late_no_grace_first_band():
    ev = run(first_in=ist(MON, 8, 1), last_out=ist(MON, 17, 0))
    assert ev.flags == [pol.LATE] and ev.late_minutes == 1
    assert ev.fine_amount == 200.0 and ev.day_status == "LATE"
    assert ev.reference_kind == "SHIFT" and ev.reference_at == ist(MON, 8, 0)


def test_n3_left_early_short_hours_is_mention_only():
    shift = pol.AppliedShift(False, "08:00", "17:00", 8 * 60, "PATTERN")
    ev = run(shift=shift, first_in=ist(MON, 7, 55), last_out=ist(MON, 13, 0))
    assert ev.flags == [pol.SHORT_HOURS]
    assert ev.fine_amount == 0 and ev.day_status == "PRESENT"  # no half-day, no deduction


def test_n4_late_fine_applies_even_when_hours_completed():
    ev = run(first_in=ist(MON, 8, 5), last_out=ist(MON, 17, 5))
    assert pol.LATE in ev.flags and ev.fine_amount == 200.0


def test_n5_very_late_is_top_band_no_half_day():
    ev = run(first_in=ist(MON, 12, 0), last_out=ist(MON, 17, 0))
    assert ev.late_minutes == 240 and ev.fine_amount == 1000.0 and ev.day_status == "LATE"


def test_default_fine_mode_is_slab_bands():
    assert pol.Policy().fine_mode == "slab"
    for minutes, fine in ((1, 200.0), (5, 200.0), (6, 500.0), (10, 500.0), (11, 1000.0)):
        ev = run(first_in=ist(MON, 8, 0) + timedelta(minutes=minutes), last_out=ist(MON, 17, 0))
        assert ev.fine_amount == fine, minutes


def test_fixed_mode_still_available():
    ev = run(first_in=ist(MON, 8, 30), last_out=ist(MON, 17, 0),
             policy=pol.Policy(fine_mode="fixed", fixed_fine_amount=200))
    assert ev.late_minutes == 30 and ev.fine_amount == 200.0


def test_n7_weekly_off_work_is_comp_off_and_toggle():
    ev = run(day=SUN, shift=OFF, first_in=ist(SUN, 9, 0), last_out=ist(SUN, 13, 0))
    assert ev.flags == [pol.COMP_OFF] and ev.fine_amount == 0
    off = run(
        day=SUN, shift=OFF, first_in=ist(SUN, 9, 0), last_out=ist(SUN, 13, 0),
        policy=pol.Policy(comp_off_non_teaching=False),
    )
    assert off.flags == []


def test_holiday_work_is_comp_off():
    ev = run(is_holiday=True, first_in=ist(MON, 11, 0), last_out=ist(MON, 14, 0))
    assert ev.flags == [pol.COMP_OFF] and ev.fine_amount == 0


def test_n8_only_in_punch_is_incomplete_judged_by_in():
    ev = run(first_in=ist(MON, 8, 3))
    assert set(ev.flags) == {pol.INCOMPLETE, pol.LATE}
    assert ev.signoff == "MISSING" and ev.fine_amount == 200.0


def test_n9_first_in_last_out_and_duplicate_taps():
    first, last = pol.collapse_punches(
        [ist(MON, 13, 0), ist(MON, 7, 58), ist(MON, 17, 2), ist(MON, 14, 0)], 120,
    )
    assert first == ist(MON, 7, 58) and last == ist(MON, 17, 2)
    # §9: a repeated tap within the window is one punch → incomplete, not a
    # zero-minute complete day.
    first, last = pol.collapse_punches([ist(MON, 8, 0), ist(MON, 8, 1)], 120)
    assert first == ist(MON, 8, 0) and last is None


def test_no_shift_for_a_working_day_warns_without_fine():
    blank = pol.AppliedShift(False, None, None, None, "PATTERN")
    ev = run(shift=blank, first_in=ist(MON, 11, 0), last_out=ist(MON, 17, 0))
    assert ev.flags == [pol.NO_SHIFT] and ev.fine_amount == 0


def test_future_toggles_grace_half_day_slab():
    ev = run(first_in=ist(MON, 8, 5), last_out=ist(MON, 17, 0), policy=pol.Policy(grace_minutes=5))
    assert pol.LATE not in ev.flags
    ev = run(
        first_in=ist(MON, 8, 0), last_out=ist(MON, 10, 0),
        policy=pol.Policy(half_day_enabled=True, half_day_minutes=240),
    )
    assert ev.day_status == "HALF_DAY"
    slabs = [
        LateFineSlab(min_minutes=1, max_minutes=5, fine_amount=200, color_hex="#000000", label="a"),
        LateFineSlab(min_minutes=6, max_minutes=None, fine_amount=1000, color_hex="#000000", label="b"),
    ]
    ev = run(
        first_in=ist(MON, 8, 9), last_out=ist(MON, 17, 0),
        policy=pol.Policy(fine_mode="slab"), slabs=slabs,
    )
    assert ev.fine_amount == 1000.0


def test_absent_and_weekly_off_without_punch():
    assert run().day_status == "ABSENT"
    assert run(shift=OFF).day_status == "WO"
    assert run(is_holiday=True).day_status == "HOLIDAY"


# ── Teachers (FRS §4.2 / §5.1) ──────────────────────────────────────────────


def teacher(**kw):
    kw.setdefault("shift", pol.AppliedShift(False, "11:00", "19:00", None, "PATTERN"))
    return run(staff_type=pol.TEACHING, **kw)


def test_t1_punch_early_is_on_time_for_the_lecture():
    ev = teacher(first_in=ist(MON, 9, 0), last_out=ist(MON, 18, 0), first_lecture=lecture(11, 0))
    assert ev.flags == [] and ev.reference_kind == "LECTURE"


def test_t2_t4_late_against_first_lecture():
    ev = teacher(first_in=ist(MON, 11, 10), last_out=ist(MON, 18, 0), first_lecture=lecture(11, 0))
    assert ev.flags == [pol.LATE] and ev.late_minutes == 10 and ev.fine_amount == 500.0
    ev = teacher(first_in=ist(MON, 11, 30), last_out=ist(MON, 18, 0), first_lecture=lecture(11, 0))
    assert ev.late_minutes == 30


def test_t2_lecture_started_late_even_though_punched_early():
    # Pseudo-logic: "first lecture start > scheduled first lecture time → LATE".
    ev = teacher(
        first_in=ist(MON, 9, 0), last_out=ist(MON, 18, 0),
        first_lecture=lecture(11, 0, actual=(11, 7)),
    )
    assert ev.flags == [pol.LATE] and ev.late_minutes == 7


def test_t3_shift_is_ignored_teacher_judged_on_lecture_time():
    # Shift 11:00 but first lecture 13:00 → arriving 12:30 is on time.
    ev = teacher(first_in=ist(MON, 12, 30), last_out=ist(MON, 18, 0), first_lecture=lecture(13, 0))
    assert ev.flags == [] and ev.fine_amount == 0


def test_t5_lecture_missed_is_flag_only():
    ev = teacher(first_in=ist(MON, 9, 0), last_out=ist(MON, 18, 0), first_lecture=lecture(11, 0, missed=True))
    assert ev.flags == [pol.LECTURE_MISSED] and ev.fine_amount == 0


def test_t6_no_lecture_no_fine():
    ev = teacher(first_in=ist(MON, 15, 0), last_out=ist(MON, 18, 0), first_lecture=None)
    assert ev.flags == [] and ev.reference_kind is None


def test_t9_teacher_weekly_off_comp_off_even_if_non_teaching_toggle_off():
    ev = teacher(
        shift=OFF, first_in=ist(MON, 11, 0), last_out=ist(MON, 14, 0),
        first_lecture=lecture(11, 0), policy=pol.Policy(comp_off_non_teaching=False),
    )
    assert ev.flags == [pol.COMP_OFF] and ev.fine_amount == 0


# ── Shift resolution (FRS §3, N6, N10) ──────────────────────────────────────


def _staff(**kw) -> Staff:
    return Staff(
        branch_id=BRANCH, emp_code="92001", first_name="Office", last_name="Staff",
        department_id=uuid.uuid4(), staff_type=kw.pop("staff_type", pol.NON_TEACHING), **kw,
    )


def test_n6_day_wise_pattern_and_n10_override():
    s = _staff()
    patterns = {
        wd: StaffShiftPattern(weekday=wd, is_weekly_off=False, shift_start="08:00", shift_end="17:00")
        for wd in range(5)
    }
    patterns[5] = StaffShiftPattern(weekday=5, is_weekly_off=False, shift_start="10:00", shift_end="19:00")
    patterns[6] = StaffShiftPattern(weekday=6, is_weekly_off=True)
    assert pol.resolve_shift(MON, s, patterns, None).start == "08:00"
    assert pol.resolve_shift(SAT, s, patterns, None).start == "10:00"
    assert pol.resolve_shift(SUN, s, patterns, None).is_off
    ov = StaffShiftOverride(override_date=MON, is_weekly_off=False, shift_start="09.30", shift_end="18:00")
    got = pol.resolve_shift(MON, s, patterns, ov)
    assert got.start == "09:30" and got.source == "OVERRIDE"


def test_no_pattern_falls_back_to_legacy_shift():
    s = _staff(shift_start="08.15", weekly_off_days="6")
    assert pol.resolve_shift(MON, s, None, None).start == "08:15"
    assert pol.resolve_shift(SUN, s, None, None).is_off


def test_shift_validation():
    with pytest.raises(HTTPException):
        shifts.validate_day(is_off=False, start="17:00", end="08:00", label="Mon")
    with pytest.raises(HTTPException):
        shifts.validate_day(is_off=False, start=None, end="17:00", label="Mon")
    assert shifts.validate_day(is_off=True, start="x", end="y", label="Sun") == (None, None)
    assert shifts.validate_day(is_off=False, start="8.00", end="1700", label="Mon") == ("08:00", "17:00")


# ── DB-backed flows ─────────────────────────────────────────────────────────


async def _dept(db: AsyncSession, name: str) -> Department:
    d = Department(branch_id=BRANCH, name=name, id_range_start=1, id_range_end=99999)
    db.add(d)
    await db.flush()
    return d


async def _office(db: AsyncSession, code="92001") -> Staff:
    await _seed_bands(db)
    dept = await _dept(db, f"Admin {code}")
    s = Staff(
        branch_id=BRANCH, emp_code=code, first_name="Office", last_name=code,
        department_id=dept.id, staff_type=pol.NON_TEACHING,
    )
    db.add(s)
    await db.flush()
    return s


async def _teacher_staff(db: AsyncSession) -> Staff:
    await _seed_bands(db)
    dept = await _dept(db, "MSA-Teachers")
    s = Staff(
        branch_id=BRANCH, emp_code="91001", first_name="Teach", last_name="Er",
        department_id=dept.id, staff_type=pol.TEACHING, linked_teacher_id=TEACHER_ID,
    )
    db.add(s)
    await db.flush()
    return s


async def _week(db, staff: Staff, *, sat="10:00", sun_off=True):
    await shifts.set_week(
        db, branch_id=BRANCH, staff_ids=[staff.id], user_id=ADMIN,
        days=[
            {"weekday": wd, "is_weekly_off": False, "shift_start": "08:00",
             "shift_end": "17:00", "min_work_minutes": 480}
            for wd in range(5)
        ] + [
            {"weekday": 5, "is_weekly_off": False, "shift_start": sat, "shift_end": "19:00"},
            {"weekday": 6, "is_weekly_off": sun_off},
        ],
    )


async def _punch(db, staff: Staff, *instants: datetime):
    for t in instants:
        db.add(StaffRawPunchLog(
            staff_id=staff.id, branch_id=BRANCH, punch_timestamp=t,
            device_id="biomax",
        ))
    await db.flush()


async def _lecture(db, d: date, h: int, m: int, **kw) -> Lecture:
    lec = Lecture(
        branch_id=BRANCH, academic_year_id=AY, batch_id=BATCH, subject_id=SUBJECT,
        teacher_id=kw.pop("teacher_id", TEACHER_ID),
        scheduled_start=ist(d, h, m), scheduled_end=ist(d, h + 1, m),
        lecture_status=kw.pop("lecture_status", "scheduled"), **kw,
    )
    db.add(lec)
    await db.flush()
    return lec


async def test_rebuild_non_teaching_day_uses_that_days_shift(db_session: AsyncSession, seed_data):
    s = await _office(db_session)
    await _week(db_session, s)
    await _punch(db_session, s, ist(SAT, 10, 4), ist(SAT, 19, 0))
    row = await sds.rebuild_daily(db_session, staff_id=s.id, branch_id=BRANCH, day=SAT)
    assert row.flags == [pol.LATE] and row.late_minutes == 4
    assert float(row.fine_amount) == 200.0 and row.shift_start_applied == "10:00"
    assert row.evaluated_at is not None and row.staff_type == pol.NON_TEACHING


async def test_t7_t8_teacher_first_lecture_reschedule_and_cancel(db_session: AsyncSession, seed_data):
    s = await _teacher_staff(db_session)
    first = await _lecture(db_session, MON, 11, 0)
    await _lecture(db_session, MON, 14, 0)  # T8: only the first counts
    await _lecture(db_session, MON, 9, 0, lecture_status="cancelled")  # skipped
    await _punch(db_session, s, ist(MON, 11, 20), ist(MON, 18, 0))
    row = await sds.rebuild_daily(db_session, staff_id=s.id, branch_id=BRANCH, day=MON)
    assert row.reference_kind == "LECTURE" and row.late_minutes == 20 and pol.LATE in row.flags

    # T7: admin reschedules the first lecture to 11:30 → on time after recalc.
    first.scheduled_start = ist(MON, 11, 30)
    await db_session.flush()
    # FRS §9: nothing changes until an explicit recalculation …
    assert row.late_minutes == 20
    await pol.recalculate(db_session, branch_id=BRANCH, start=MON, end=MON)
    await db_session.refresh(row)
    assert row.flags == [] and float(row.fine_amount) == 0


async def test_t5_substitute_delivered_first_lecture_is_missed(db_session: AsyncSession, seed_data):
    s = await _teacher_staff(db_session)
    from app.modules.teacher.models.teacher_models import Teacher

    sub = Teacher(
        id=uuid.uuid4(), branch_id=BRANCH, first_name="Sub", last_name="T",
        email="sub@test.com", status="active", is_deleted=False,
    )
    db_session.add(sub)
    await db_session.flush()
    await _lecture(db_session, MON, 11, 0, actual_teacher_id=sub.id)
    await _punch(db_session, s, ist(MON, 9, 0), ist(MON, 18, 0))
    row = await sds.rebuild_daily(db_session, staff_id=s.id, branch_id=BRANCH, day=MON)
    assert row.flags == [pol.LECTURE_MISSED] and float(row.fine_amount) == 0


async def test_t11_manual_punch_with_reason_recalculates(db_session: AsyncSession, seed_data):
    s = await _office(db_session)
    await _week(db_session, s)
    row = await sds.manual_mark(
        db_session, staff_id=s.id, branch_id=BRANCH, day=MON, in_time="08.10",
        out_time="17:00", user_id=ADMIN, reason="Device failure",
    )
    assert row.source == "MANUAL" and row.manual_reason == "Device failure"
    assert set(row.flags) == {pol.MANUAL_PUNCH, pol.LATE} and float(row.fine_amount) == 500.0
    # A later biometric rebuild keeps the hand-entered times (human wins).
    await _punch(db_session, s, ist(MON, 7, 50))
    again = await sds.rebuild_daily(db_session, staff_id=s.id, branch_id=BRANCH, day=MON)
    assert again.first_in == row.first_in and pol.MANUAL_PUNCH in again.flags


async def test_holiday_table_drives_comp_off(db_session: AsyncSession, seed_data):
    s = await _office(db_session)
    await _week(db_session, s)
    db_session.add(Holiday(branch_id=BRANCH, holiday_date=MON, name="Festival"))
    await _punch(db_session, s, ist(MON, 10, 0), ist(MON, 13, 0))
    row = await sds.rebuild_daily(db_session, staff_id=s.id, branch_id=BRANCH, day=MON)
    assert row.flags == [pol.COMP_OFF] and float(row.fine_amount) == 0


async def test_override_used_for_that_date(db_session: AsyncSession, seed_data):
    s = await _office(db_session)
    await _week(db_session, s)
    await shifts.upsert_override(
        db_session, branch_id=BRANCH, staff_id=s.id, override_date=MON, is_weekly_off=False,
        shift_start="09:00", shift_end="18:00", min_work_minutes=None, reason="Exam duty",
        user_id=ADMIN,
    )
    await _punch(db_session, s, ist(MON, 8, 55), ist(MON, 18, 0))
    row = await sds.rebuild_daily(db_session, staff_id=s.id, branch_id=BRANCH, day=MON)
    assert row.flags == [] and row.shift_start_applied == "09:00"
    listed = await shifts.list_overrides(db_session, branch_id=BRANCH, start=MON, end=MON)
    assert listed[0]["reason"] == "Exam duty"
    await shifts.delete_override(db_session, branch_id=BRANCH, override_id=listed[0]["id"], user_id=ADMIN)
    assert await shifts.list_overrides(db_session, branch_id=BRANCH, start=MON, end=MON) == []


async def test_shift_overview_and_bulk_apply(db_session: AsyncSession, seed_data):
    a, b = await _office(db_session, "92001"), await _office(db_session, "92002")
    rows = {r["emp_code"]: r for r in await shifts.overview(db_session, branch_id=BRANCH)}
    assert rows["92001"]["configured"] is False
    await _week(db_session, a)
    await shifts.set_week(
        db_session, branch_id=BRANCH, staff_ids=[a.id, b.id], user_id=ADMIN,
        days=[{"weekday": wd, "is_weekly_off": wd == 6, "shift_start": None if wd == 6 else "09:00",
               "shift_end": None if wd == 6 else "18:00"} for wd in range(7)],
    )
    rows = {r["emp_code"]: r for r in await shifts.overview(db_session, branch_id=BRANCH)}
    assert rows["92001"]["configured"] and rows["92002"]["configured"]
    assert rows["92002"]["week"][0]["shift_start"] == "09:00" and rows["92002"]["week"][6]["is_weekly_off"]
    with pytest.raises(HTTPException):
        await shifts.set_week(
            db_session, branch_id=BRANCH, staff_ids=[a.id], user_id=ADMIN,
            days=[{"weekday": wd, "shift_start": "10:00", "shift_end": "09:00"} for wd in range(7)],
        )


async def test_exceptions_report_lists_and_summary(db_session: AsyncSession, seed_data):
    office = await _office(db_session)
    await _week(db_session, office)
    t = await _teacher_staff(db_session)
    await _lecture(db_session, MON, 11, 0)
    await _punch(db_session, office, ist(MON, 8, 5), ist(MON, 12, 0))   # late + short
    await _punch(db_session, office, ist(SUN, 9, 0), ist(SUN, 12, 0))   # comp-off
    await _punch(db_session, t, ist(MON, 11, 3))                         # late + incomplete
    await pol.recalculate(db_session, branch_id=BRANCH, start=MON, end=SUN)

    data = await exc.exceptions(db_session, branch_id=BRANCH, start=MON, end=SUN)
    summ = {s["emp_code"]: s for s in data["summary"]}
    assert summ["92001"]["late_days"] == 1 and summ["92001"]["short_hours"] == 1
    assert summ["92001"]["comp_off"] == 1 and summ["92001"]["fine_total"] == 200.0
    assert summ["91001"]["incomplete"] == 1 and summ["91001"]["late_days"] == 1
    assert data["totals"]["fine_total"] == 400.0 and data["unevaluated_days"] == 0

    only_t = await exc.exceptions(db_session, branch_id=BRANCH, start=MON, end=SUN, staff_type=pol.TEACHING)
    assert {r["emp_code"] for r in only_t["rows"]} == {"91001"}

    wb = load_workbook(io.BytesIO(exc.build_xlsx(data, "MSA")))
    assert wb.sheetnames[0] == "Fine Summary"
    assert {"Late - Teaching", "Late - Non-Teaching", "Lecture Missed", "Short Hours",
            "Incomplete Punch", "Comp-Off Register", "Manual Punches"} <= set(wb.sheetnames)
    assert wb["Late - Non-Teaching"].cell(row=5, column=2).value == "92001"

    cal = await exc.calendar(db_session, branch_id=BRANCH, staff_id=office.id, year=2026, month=12)
    by = {d["date"]: d for d in cal["days"]}
    assert by[MON]["status"] == "LATE" and by[SUN]["flags"] == [pol.COMP_OFF]
    assert by[date(2026, 12, 8)]["status"] == "ABSENT" and by[date(2026, 12, 20)]["status"] == "WO"

    with pytest.raises(HTTPException):
        await exc.exceptions(db_session, branch_id=BRANCH, start=MON, end=MON + timedelta(days=70))


async def test_monthly_cap_and_legacy_rows_not_rewritten(db_session: AsyncSession, seed_data):
    s = await _office(db_session)
    await _week(db_session, s)
    db_session.add(StaffAttendancePolicy(
        branch_id=BRANCH, fine_mode="fixed", fixed_fine_amount=300, monthly_fine_cap=500,
    ))
    for n in range(3):
        d = MON + timedelta(days=n)
        await _punch(db_session, s, ist(d, 8, 10), ist(d, 17, 0))
    # A pre-policy row (never evaluated) keeps its legacy figures until recalculated.
    db_session.add(StaffDailyAttendance(
        staff_id=s.id, branch_id=BRANCH, attendance_date=date(2026, 12, 1),
        first_in=ist(date(2026, 12, 1), 7, 0), day_status="PRESENT", signoff="NA",
        source="BIOMETRIC",
    ))
    await pol.recalculate(db_session, branch_id=BRANCH, start=MON, end=MON + timedelta(days=2))
    data = await exc.exceptions(db_session, branch_id=BRANCH, start=date(2026, 12, 1), end=date(2026, 12, 31))
    sm = data["summary"][0]
    assert sm["fine_before_cap"] == 900.0 and sm["fine_total"] == 500.0
    assert data["unevaluated_days"] == 1


async def test_payroll_required_days_per_staff_type_and_policy_fine(db_session: AsyncSession, seed_data):
    office = await _office(db_session)
    t = await _teacher_staff(db_session)
    await _week(db_session, office)
    db_session.add(PayrollMonthSettings(
        branch_id=BRANCH, year=2026, month=12, required_days=26,
        required_days_teaching=24, required_days_non_teaching=26, lifecycle="OPEN",
    ))
    await _punch(db_session, office, ist(MON, 8, 5), ist(MON, 17, 0))   # late → 200
    await _punch(db_session, office, ist(SUN, 9, 0), ist(SUN, 13, 0))   # comp-off
    await _lecture(db_session, MON, 11, 0)
    await _punch(db_session, t, ist(MON, 10, 0), ist(MON, 18, 0))       # on time
    await pol.recalculate(db_session, branch_id=BRANCH, start=MON, end=SUN)

    comps = {c.staff_id: c for c in await payroll_service.preview_month(
        db_session, branch_id=BRANCH, year=2026, month=12,
    )}
    assert comps[t.id].required_days == 24 and comps[office.id].required_days == 26
    assert comps[office.id].late_fine_total == 200.0 and comps[office.id].late_days == 1
    assert comps[office.id].comp_off_days == 1 and comps[office.id].present_days == 2
    assert comps[t.id].late_fine_total == 0 and comps[t.id].staff_type == pol.TEACHING


async def test_hourly_refresh_rejudges_today_only(db_session: AsyncSession, seed_data):
    from app.modules.attendance.jobs import tasks

    s = await _office(db_session)
    await _week(db_session, s)
    await _punch(db_session, s, ist(MON, 8, 30), ist(MON, 17, 0))
    now = ist(MON, 15, 0)
    assert tasks.staff_refresh_days(now, TZ) == [MON]
    assert tasks.staff_refresh_days(ist(MON, 0, 20), TZ) == [MON - timedelta(days=1), MON]
    await tasks.run_staff_policy_refresh(db_session, now)
    row = (await db_session.execute(
        select(StaffDailyAttendance).where(StaffDailyAttendance.staff_id == s.id)
    )).scalar_one()
    assert row.flags == [pol.LATE]


# ── API ─────────────────────────────────────────────────────────────────────


async def _admin_token(client) -> str:
    r = await client.post("/api/v1/auth/login", json={"email": "admin@test.com", "password": "Admin123!"})
    return r.cookies["access_token"]


async def test_api_shifts_policy_recalc_exceptions(client, db_session: AsyncSession, seed_data):
    s = await _office(db_session)
    await _punch(db_session, s, ist(MON, 8, 2), ist(MON, 17, 0))
    await db_session.commit()
    tok = {"access_token": await _admin_token(client)}
    q = f"branch_id={BRANCH}"

    r = await client.put(f"/api/v1/staff/shifts?{q}", cookies=tok, json={
        "staff_ids": [str(s.id)],
        "days": [{"weekday": wd, "is_weekly_off": wd == 6,
                  "shift_start": None if wd == 6 else "08:00",
                  "shift_end": None if wd == 6 else "17:00"} for wd in range(7)],
    })
    assert r.status_code == 200, r.text
    assert next(x for x in r.json() if x["emp_code"] == "92001")["configured"]

    r = await client.put(f"/api/v1/staff/attendance-policy?{q}", cookies=tok, json={"fixed_fine_amount": 150})
    assert r.status_code == 200 and r.json()["fixed_fine_amount"] == 150
    r = await client.put(f"/api/v1/staff/attendance-policy?{q}", cookies=tok, json={"fine_mode": "bogus"})
    assert r.status_code == 422

    r = await client.post(f"/api/v1/staff/attendance/recalculate?{q}", cookies=tok,
                          json={"start": MON.isoformat(), "end": MON.isoformat()})
    assert r.status_code == 200 and r.json()["evaluated"] == 1

    r = await client.get(f"/api/v1/staff/exceptions?{q}&start={MON}&end={MON}", cookies=tok)
    assert r.status_code == 200
    # Default slab mode: 2 min late → first band (the fixed amount isn't used).
    assert r.json()["rows"][0]["fine"] == 200.0 and r.json()["rows"][0]["flags"] == ["LATE"]

    r = await client.get(f"/api/v1/staff/exceptions/export?{q}&start={MON}&end={MON}", cookies=tok)
    assert r.status_code == 200 and r.content[:2] == b"PK"

    r = await client.get(f"/api/v1/staff/day-register?{q}&day={MON}", cookies=tok)
    row = next(x for x in r.json() if x["emp_code"] == "92001")
    assert row["flags"] == ["LATE"] and row["fine"] == 200.0 and row["reference"] == "08:00"

    r = await client.post(f"/api/v1/staff/manual-mark?{q}", cookies=tok, json={
        "staff_id": str(s.id), "day": SUN.isoformat(), "in_time": "09:00", "out_time": "12:00",
    })
    assert r.status_code == 422  # reason is mandatory
    r = await client.post(f"/api/v1/staff/manual-mark?{q}", cookies=tok, json={
        "staff_id": str(s.id), "day": SUN.isoformat(), "in_time": "09:00",
        "out_time": "12:00", "reason": "Forgot to punch",
    })
    assert r.status_code == 200 and set(r.json()["flags"]) == {"MANUAL_PUNCH", "COMP_OFF"}

    r = await client.get(f"/api/v1/staff/{s.id}/calendar?{q}&year=2026&month=12", cookies=tok)
    assert r.status_code == 200 and len(r.json()["days"]) == 31

    r = await client.patch(f"/api/v1/staff/{s.id}?{q}", cookies=tok, json={"staff_type": "TEACHING"})
    assert r.status_code == 200 and r.json()["staff_type"] == "TEACHING"


async def test_api_policy_write_requires_admin(client, db_session: AsyncSession, seed_data):
    r = await client.post("/api/v1/auth/login", json={"email": "teacher@test.com", "password": "Teacher123!"})
    tok = {"access_token": r.cookies["access_token"]}
    r = await client.put(f"/api/v1/staff/attendance-policy?branch_id={BRANCH}", cookies=tok,
                         json={"fixed_fine_amount": 1})
    assert r.status_code == 403
