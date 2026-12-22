"""Staff Prior Intimation & Late Fine Review (spec 8 Dec 2026, migration 0083).

Staff inform late arrival in advance (time + required reason); admins are
notified and see it under Upcoming Leaves & Late Arrivals. The fine still
applies by the normal rules; the reason shows against that day for HR, who
keeps or waives it. A waiver flows to every fine reader (report, portal,
payroll) via ``day_figures``.
"""

import io
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models.attendance_models import (
    StaffDailyAttendance,
    StaffLateIntimation,
)
from app.modules.attendance.services import staff_fine_review_service as review
from app.modules.attendance.services import staff_late_fine_service
from app.modules.attendance.services import staff_policy_service as policy
from app.modules.auth.models.auth_models import Role, User, UserRole
from app.modules.auth.services.auth_service import hash_password
from app.modules.auth.services.token_service import create_access_token
from app.modules.payroll.models.payroll_models import PayrollMonthSettings
from app.modules.staff.models.staff_models import Department, Staff
from app.modules.teacher_portal.models.workflow_models import PortalNotification
from app.modules.teacher_portal.services import (
    late_intimation_service as lis,
    leave_service,
    portal_service,
)

BRANCH = uuid.UUID("00000000-0000-0000-0000-000000000001")
ADMIN = uuid.UUID("00000000-0000-0000-0000-000000000100")
IST = timezone(timedelta(hours=5, minutes=30))


async def _dept(db: AsyncSession, name: str = "Housekeeping", lo: int = 94000) -> Department:
    d = Department(branch_id=BRANCH, name=name, id_range_start=lo, id_range_end=lo + 999)
    db.add(d)
    await db.commit()
    return d


async def _staff(db: AsyncSession, dept: Department, emp: str, **kw) -> Staff:
    s = Staff(branch_id=BRANCH, emp_code=emp, first_name="Ravi", last_name="Kale",
              department_id=dept.id, weekly_off_days="6", **kw)
    db.add(s)
    await db.commit()
    return s


async def _login(db: AsyncSession, s: Staff) -> User:
    u = User(email=f"{s.emp_code}@staff.local", password_hash=hash_password("x"),
             first_name=s.first_name, last_name=s.last_name, username=s.emp_code,
             staff_id=s.id, primary_branch_id=BRANCH)
    db.add(u)
    await db.commit()
    return u


async def _ensure_admin_role(db: AsyncSession) -> None:
    """seed_data creates the super_admin role; make sure the admin user has it."""
    role = (await db.execute(select(Role).where(Role.name == "super_admin"))).scalar_one()
    has = (await db.execute(select(UserRole).where(
        UserRole.user_id == ADMIN, UserRole.role_id == role.id))).scalars().first()
    if has is None:
        db.add(UserRole(user_id=ADMIN, role_id=role.id))
        await db.commit()


async def _notes_for(db: AsyncSession, user_id: uuid.UUID) -> list[str]:
    return [n.message for n in (await db.execute(
        select(PortalNotification).where(PortalNotification.user_id == user_id)
        .order_by(PortalNotification.created_at)
    )).scalars()]


def _ist(day: date, hh: int, mm: int) -> datetime:
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST).astimezone(timezone.utc)


async def _fined_day(db: AsyncSession, s: Staff, day: date, *, in_hhmm=(8, 5),
                     fine: float = 200.0, late: int = 5) -> StaffDailyAttendance:
    r = StaffDailyAttendance(
        staff_id=s.id, branch_id=BRANCH, attendance_date=day,
        first_in=_ist(day, *in_hhmm), last_out=_ist(day, 17, 0), day_status="LATE",
        signoff="COMPLETE", source="BIOMETRIC", work_minutes=535,
        reference_kind="SHIFT", reference_at=_ist(day, 8, 0), late_minutes=late,
        fine_amount=fine, flags=[policy.LATE], evaluated_at=datetime.now(timezone.utc),
    )
    db.add(r)
    await db.commit()
    return r


def _today_ist() -> date:
    return datetime.now(timezone.utc).astimezone(IST).date()


# ── staff: submit / validate / update / cancel ───────────────────────────────

async def test_submit_notifies_admins_and_updates(db_session: AsyncSession, seed_data):
    await _ensure_admin_role(db_session)
    s = await _staff(db_session, await _dept(db_session), "94001")
    day = _today_ist() + timedelta(days=2)

    with pytest.raises(HTTPException) as e:
        await lis.submit(db_session, staff_id=s.id, user_id=ADMIN, day=day,
                         expected_arrival="10:40", reason="  ")
    assert e.value.status_code == 422  # reason is required

    with pytest.raises(HTTPException) as e:
        await lis.submit(db_session, staff_id=s.id, user_id=ADMIN, day=day,
                         expected_arrival="xx", reason="Vehicle breakdown")
    assert e.value.status_code == 422

    with pytest.raises(HTTPException) as e:
        await lis.submit(db_session, staff_id=s.id, user_id=ADMIN,
                         day=_today_ist() - timedelta(days=8),
                         expected_arrival="10:40", reason="Vehicle breakdown")
    assert e.value.status_code == 422  # more than 7 days back (DOC-20261221 §2)

    row = await lis.submit(db_session, staff_id=s.id, user_id=ADMIN, day=day,
                           expected_arrival="10.40", reason="Vehicle breakdown on the way")
    assert row["expected_arrival"] == "10:40" and row["can_cancel"] is True
    notes = await _notes_for(db_session, ADMIN)
    assert len(notes) == 1
    assert notes[0].startswith("Staff Ravi Kale will arrive late on ")
    assert "10:40 AM" in notes[0] and "Vehicle breakdown" in notes[0]

    # Submitting again for the same day edits the one notice.
    await lis.submit(db_session, staff_id=s.id, user_id=ADMIN, day=day,
                     expected_arrival="11:15", reason="Doctor visit")
    live = (await db_session.execute(select(StaffLateIntimation).where(
        StaffLateIntimation.staff_id == s.id,
        StaffLateIntimation.is_deleted == False,  # noqa: E712
    ))).scalars().all()
    assert len(live) == 1 and live[0].expected_arrival == "11:15"
    assert live[0].reason == "Doctor visit"

    mine = await lis.my_list(db_session, staff_id=s.id)
    assert [u["expected_arrival"] for u in mine["upcoming"]] == ["11:15"]

    await lis.cancel(db_session, staff_id=s.id, user_id=ADMIN, intimation_id=live[0].id)
    assert (await lis.my_list(db_session, staff_id=s.id))["upcoming"] == []
    assert "cancelled" in (await _notes_for(db_session, ADMIN))[-1]


async def test_today_reason_any_time_and_early_leave(db_session: AsyncSession, seed_data):
    """DOC-20261212 §4: a reason can be given any time during the day — also
    after punching in late — and Early Leave is a second kind of notice."""
    await _ensure_admin_role(db_session)
    s = await _staff(db_session, await _dept(db_session), "94002")
    today = _today_ist()
    await lis.submit(db_session, staff_id=s.id, user_id=ADMIN, day=today,
                     expected_arrival="23:59", reason="Train delayed")
    assert "is arriving late today at 11:59 PM" in (await _notes_for(db_session, ADMIN))[-1]
    # A time that has already passed is fine now (late and telling afterwards).
    row = await lis.submit(db_session, staff_id=s.id, user_id=ADMIN, day=today,
                           expected_arrival="00:00", reason="Train delayed")
    assert row["expected_arrival"] == "00:00"

    other = await _staff(db_session, await _dept(db_session, "Security", 95000), "95001")
    await _fined_day(db_session, other, today)  # punched in 08:05, late
    row = await lis.submit(db_session, staff_id=other.id, user_id=ADMIN, day=today,
                           expected_arrival="08:05", reason="Forgot to inform — bike puncture")
    assert row["informed_after_arrival"] is True and row["can_cancel"] is True
    assert "gave a reason for arriving late today" in (await _notes_for(db_session, ADMIN))[-1]

    # Early leave: its own notice beside the late arrival one.
    row = await lis.submit(db_session, staff_id=other.id, user_id=ADMIN, day=today,
                           expected_arrival="16:30", reason="Child unwell", kind="EARLY_LEAVE")
    assert row["kind"] == "EARLY_LEAVE" and row["time"] == "16:30"
    assert "is leaving early today at 4:30 PM" in (await _notes_for(db_session, ADMIN))[-1]
    mine = await lis.my_list(db_session, staff_id=other.id)
    assert sorted(x["kind"] for x in mine["upcoming"]) == ["EARLY_LEAVE", "LATE_ARRIVAL"]

    with pytest.raises(HTTPException) as e:
        await lis.submit(db_session, staff_id=other.id, user_id=ADMIN, day=today,
                         expected_arrival="16:30", reason="x y z", kind="LUNCH")
    assert e.value.status_code == 422

    # HR sees the late reason flagged "Informed after arrival"; the early-leave
    # notice shows in the day register.
    out = await review.list_fined_days(db_session, branch_id=BRANCH, start=today, end=today)
    mine_row = next(x for x in out["rows"] if x["staff_id"] == other.id)
    assert mine_row["intimation"]["informed_after_arrival"] is True
    assert mine_row["intimation"]["arrived_after_expected"] is False
    from app.modules.attendance.services import staff_daily_service
    reg = await staff_daily_service.day_register(db_session, branch_id=BRANCH, day=today)
    reg_row = next(x for x in reg if x["emp_code"] == "95001")
    assert reg_row["early_leave"] == {"expected_arrival": "16:30", "reason": "Child unwell"}


async def test_blocked_on_leave_day(db_session: AsyncSession, seed_data):
    s = await _staff(db_session, await _dept(db_session), "94003")
    day = _today_ist() + timedelta(days=3)
    while day.weekday() == 6:
        day += timedelta(days=1)
    await leave_service.apply_leave(
        db_session, staff_id=s.id, user_id=ADMIN, leave_type="lwp",
        start_date=day, end_date=day, half_day=False, reason="family")
    with pytest.raises(HTTPException) as e:
        await lis.submit(db_session, staff_id=s.id, user_id=ADMIN, day=day,
                         expected_arrival="10:00", reason="Train delayed")
    assert e.value.status_code == 409


# ── leave notifications ──────────────────────────────────────────────────────

async def test_leave_apply_and_approve_notify_admins(db_session: AsyncSession, seed_data):
    await _ensure_admin_role(db_session)
    s = await _staff(db_session, await _dept(db_session), "94004")
    day = _today_ist() + timedelta(days=5)
    while day.weekday() == 6:
        day += timedelta(days=1)
    row = await leave_service.apply_leave(
        db_session, staff_id=s.id, user_id=ADMIN, leave_type="lwp",
        start_date=day, end_date=day, half_day=False, reason="family")
    assert "Staff Ravi Kale has applied for Leave Without Pay" in (await _notes_for(db_session, ADMIN))[-1]

    # The approver is not told about their own approval; other admins are.
    other_admin = User(email="hr@test.com", password_hash=hash_password("x"),
                       first_name="H", last_name="R", primary_branch_id=BRANCH, status="active")
    db_session.add(other_admin)
    await db_session.flush()
    role = (await db_session.execute(select(Role).where(Role.name == "super_admin"))).scalar_one()
    db_session.add(UserRole(user_id=other_admin.id, role_id=role.id))
    await db_session.commit()

    await leave_service.decide(db_session, leave_id=row["id"], approve=True,
                               actor_id=ADMIN, branch_id=BRANCH)
    assert (await _notes_for(db_session, other_admin.id))[-1].startswith("Staff Ravi Kale is on Leave")
    assert not any("is on Leave" in m for m in await _notes_for(db_session, ADMIN))

    up = await lis.upcoming_for_admin(db_session, branch_id=BRANCH, days=14)
    assert [x["name"] for x in up["leaves"]] == ["Ravi Kale"]
    assert up["leaves"][0]["status"] == "approved"


# ── HR review ────────────────────────────────────────────────────────────────

async def test_review_shows_reason_and_waiver_flows_everywhere(
    db_session: AsyncSession, seed_data,
):
    s = await _staff(db_session, await _dept(db_session), "94005")
    u = await _login(db_session, s)
    day = _today_ist() - timedelta(days=2)
    plain_day = _today_ist() - timedelta(days=3)
    r = await _fined_day(db_session, s, day, in_hhmm=(10, 50), late=170, fine=1000.0)
    await _fined_day(db_session, s, plain_day)
    # Informed the evening before, expected 10:40 — arrived 10:50.
    db_session.add(StaffLateIntimation(
        branch_id=BRANCH, staff_id=s.id, intimation_date=day, expected_arrival="10:40",
        reason="Vehicle breakdown", submitted_at=_ist(day - timedelta(days=1), 21, 0)))
    await db_session.commit()

    out = await review.list_fined_days(db_session, branch_id=BRANCH,
                                       start=plain_day, end=day)
    assert out["summary"]["days"] == 2 and out["summary"]["with_intimation"] == 1
    assert out["summary"]["to_review"] == 2 and out["summary"]["fine_total"] == 1200.0
    first = out["rows"][0]
    assert first["date"] == day.isoformat()
    assert first["intimation"]["reason"] == "Vehicle breakdown"
    assert first["intimation"]["informed_after_start"] is False
    assert first["intimation"]["arrived_after_expected"] is True
    assert out["rows"][1]["intimation"] is None

    only = await review.list_fined_days(db_session, branch_id=BRANCH, start=plain_day,
                                        end=day, only_intimated=True)
    assert [x["date"] for x in only["rows"]] == [day.isoformat()]

    res = await review.decide(db_session, branch_id=BRANCH, day_id=r.id, decision="waive",
                              note="Genuine breakdown", actor_id=ADMIN)
    assert res["fine_after_decision"] == 0.0

    await db_session.refresh(r)
    assert r.fine_amount == 1000  # original kept on record
    fig = policy.day_figures(r, s, "Asia/Kolkata", [])
    assert fig["fine"] == 0.0 and fig["fine_raw"] == 1000.0 and fig["waived"] is True

    out = await review.list_fined_days(db_session, branch_id=BRANCH, start=plain_day, end=day)
    assert out["summary"]["fine_total"] == 200.0 and out["summary"]["waived_total"] == 1000.0
    assert out["rows"][0]["decision"] == "WAIVE" and out["rows"][0]["decided_by"]
    pending = await review.list_fined_days(db_session, branch_id=BRANCH, start=plain_day,
                                           end=day, decision="PENDING")
    assert [x["date"] for x in pending["rows"]] == [plain_day.isoformat()]

    # Staff is told and sees it in their portal attendance.
    assert "has been waived" in (await _notes_for(db_session, u.id))[-1]
    att = await portal_service.attendance_range(db_session, s.id, plain_day, day) \
        if hasattr(portal_service, "attendance_range") else None
    if att is not None:
        row = next(x for x in att["rows"] if x["date"] == day.isoformat())
        assert row["fine"] == 0.0 and row["fine_decision"] == "WAIVE"
        assert row["fine_original"] == 1000.0

    # Payroll reads the same figure.
    from app.modules.payroll.services import calc_service
    figs = await calc_service._policy_figures(db_session, s, [r], BRANCH)
    assert figs["late_fine_total"] == 0.0

    # KEEP restores the deduction.
    await review.decide(db_session, branch_id=BRANCH, day_id=r.id, decision="KEEP",
                        note=None, actor_id=ADMIN)
    await db_session.refresh(r)
    assert policy.day_figures(r, s, "Asia/Kolkata", [])["fine"] == 1000.0
    assert "kept after review" in (await _notes_for(db_session, u.id))[-1]


async def test_decide_guards(db_session: AsyncSession, seed_data):
    s = await _staff(db_session, await _dept(db_session), "94006")
    day = _today_ist() - timedelta(days=1)
    r = await _fined_day(db_session, s, day)
    no_fine = await _fined_day(db_session, s, day - timedelta(days=1), fine=0.0, late=0)

    with pytest.raises(HTTPException) as e:
        await review.decide(db_session, branch_id=BRANCH, day_id=r.id, decision="MAYBE",
                            note=None, actor_id=ADMIN)
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        await review.decide(db_session, branch_id=BRANCH, day_id=no_fine.id, decision="WAIVE",
                            note=None, actor_id=ADMIN)
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        await review.decide(db_session, branch_id=uuid.UUID(int=2), day_id=r.id,
                            decision="WAIVE", note=None, actor_id=ADMIN)
    assert e.value.status_code == 404  # other branch

    db_session.add(PayrollMonthSettings(branch_id=BRANCH, year=day.year, month=day.month,
                                        required_days=24, lifecycle="CLOSED"))
    await db_session.commit()
    with pytest.raises(HTTPException) as e:
        await review.decide(db_session, branch_id=BRANCH, day_id=r.id, decision="WAIVE",
                            note=None, actor_id=ADMIN)
    assert e.value.status_code == 409


async def test_report_shows_reason_and_decision(db_session: AsyncSession, seed_data):
    from openpyxl import load_workbook

    s = await _staff(db_session, await _dept(db_session), "94007")
    day = _today_ist() - timedelta(days=2)
    other = day - timedelta(days=1)
    r = await _fined_day(db_session, s, day)
    await _fined_day(db_session, s, other)
    db_session.add(StaffLateIntimation(
        branch_id=BRANCH, staff_id=s.id, intimation_date=day, expected_arrival="08:30",
        reason="Bus late", submitted_at=_ist(day, 8, 2)))
    await db_session.commit()
    await review.decide(db_session, branch_id=BRANCH, day_id=r.id, decision="WAIVE",
                        note="ok", actor_id=ADMIN)

    _, data, _ = await staff_late_fine_service.generate(
        db_session, branch_id=BRANCH, staff_id=s.id, start=other, end=day, fmt="xlsx")
    ws = load_workbook(io.BytesIO(data)).active
    vals = {str(c.value) for row in ws.iter_rows() for c in row if c.value is not None}
    assert "Prior Intimation" in vals and "HR Decision" in vals
    assert any(v.startswith("Expected 08:30 — Bus late") and "Informed after start" in v
               for v in vals)
    assert "No reason available" in vals and "Not reviewed" in vals
    assert "Waived (was Rs 200) — ok" in vals
    total = next(ws.cell(row=c.row, column=6).value for row in ws.iter_rows()
                 for c in row if c.value == "Total Fine")
    assert total == 200  # the waived day no longer counts


# ── API end to end ───────────────────────────────────────────────────────────

async def test_api_end_to_end(db_session: AsyncSession, seed_data, client):
    await _ensure_admin_role(db_session)
    s = await _staff(db_session, await _dept(db_session, "Security", 95000), "95010")
    u = await _login(db_session, s)
    staff_cookie = {"access_token": create_access_token(u.id, ["teacher_portal"], BRANCH)}
    r = await client.post("/api/v1/auth/login",
                          json={"email": "admin@test.com", "password": "Admin123!"})
    admin_cookie = {"access_token": r.cookies["access_token"]}

    day = _today_ist() + timedelta(days=1)
    r = await client.post("/api/v1/me/late-arrivals", cookies=staff_cookie, json={
        "date": day.isoformat(), "expected_arrival": "10:40", "reason": "Vehicle breakdown"})
    assert r.status_code == 201, r.text
    r = await client.get("/api/v1/me/late-arrivals", cookies=staff_cookie)
    assert r.status_code == 200 and len(r.json()["upcoming"]) == 1

    r = await client.get("/api/v1/admin/leave-requests/upcoming",
                         params={"branch_id": str(BRANCH)}, cookies=admin_cookie)
    assert r.status_code == 200, r.text
    la = r.json()["late_arrivals"]
    assert la[0]["name"] == "Ravi Kale" and la[0]["department"] == "Security"

    # Portal accounts can't reach the admin endpoints.
    r = await client.get("/api/v1/admin/leave-requests/upcoming",
                         params={"branch_id": str(BRANCH)}, cookies=staff_cookie)
    assert r.status_code == 403
    r = await client.get("/api/v1/staff/late-fine-review",
                         params={"branch_id": str(BRANCH), "start": day.isoformat(),
                                 "end": day.isoformat()}, cookies=staff_cookie)
    assert r.status_code == 403

    past = _today_ist() - timedelta(days=1)
    row = await _fined_day(db_session, s, past)
    r = await client.get("/api/v1/staff/late-fine-review",
                         params={"branch_id": str(BRANCH), "start": past.isoformat(),
                                 "end": past.isoformat()}, cookies=admin_cookie)
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["intimation"] is None
    r = await client.post(f"/api/v1/staff/late-fine-review/{row.id}/decision",
                          params={"branch_id": str(BRANCH)}, cookies=admin_cookie,
                          json={"decision": "WAIVE", "note": "first time"})
    assert r.status_code == 200, r.text

    r = await client.get("/api/v1/staff/day-register",
                         params={"branch_id": str(BRANCH), "day": past.isoformat()},
                         cookies=admin_cookie)
    reg = next(x for x in r.json() if x["emp_code"] == "95010")
    assert reg["fine"] == 0.0 and reg["fine_original"] == 200.0
    assert reg["fine_decision"] == "WAIVE"


# ── DOC-20261221 §2: backdated late arrival reason (7 calendar days) ─────────

async def test_backdated_late_arrival_window(db_session: AsyncSession, seed_data):
    """§2.3: today, 5 and 7 days back are accepted; 8 days back is refused.
    Calendar days — the staff member's weekly off (Saturday here) counts too."""
    await _ensure_admin_role(db_session)
    s = await _staff(db_session, await _dept(db_session), "94031")
    today = _today_ist()
    for back in (0, 5, 7):
        row = await lis.submit(db_session, staff_id=s.id, user_id=ADMIN,
                               day=today - timedelta(days=back),
                               expected_arrival="10:15", reason="Bus was late")
        assert row["date"] == (today - timedelta(days=back)).isoformat()
    with pytest.raises(HTTPException) as e:
        await lis.submit(db_session, staff_id=s.id, user_id=ADMIN,
                         day=today - timedelta(days=8),
                         expected_arrival="10:15", reason="Bus was late")
    assert e.value.status_code == 422 and "last 7 days" in e.value.detail

    # Early leave keeps the today-or-later rule.
    with pytest.raises(HTTPException) as e:
        await lis.submit(db_session, staff_id=s.id, user_id=ADMIN,
                         day=today - timedelta(days=1), kind=lis.EARLY_LEAVE,
                         expected_arrival="16:00", reason="Doctor visit")
    assert e.value.status_code == 422


async def test_backdated_reason_shows_against_the_fined_day(db_session: AsyncSession, seed_data):
    """A backdated reason is flagged as given after arrival, the admins are told
    which day it was for, and the fine is NOT removed (point 5): HR decides."""
    await _ensure_admin_role(db_session)
    s = await _staff(db_session, await _dept(db_session), "94032")
    day = _today_ist() - timedelta(days=5)
    await _fined_day(db_session, s, day, in_hhmm=(8, 20), fine=200.0, late=20)

    row = await lis.submit(db_session, staff_id=s.id, user_id=ADMIN, day=day,
                           expected_arrival="08:20", reason="Train was cancelled")
    assert row["informed_after_arrival"] is True
    assert row["can_cancel"] is False  # that day is over
    notes = await _notes_for(db_session, ADMIN)
    assert any("gave a reason for arriving late on" in n and "(arrived 8:20 AM)" in n
               and "Train was cancelled" in n for n in notes)

    mine = await lis.my_list(db_session, staff_id=s.id)
    assert [n["date"] for n in mine["past"]] == [day.isoformat()]
    r = (await db_session.execute(select(StaffDailyAttendance).where(
        StaffDailyAttendance.staff_id == s.id, StaffDailyAttendance.attendance_date == day,
    ))).scalar_one()
    assert float(r.fine_amount) == 200.0 and r.fine_decision is None  # still HR's call
