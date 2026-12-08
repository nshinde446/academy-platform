"""Staff portal for every department (migration 0082).

Non-teaching staff (housekeeping, security, office, …) get portal accounts,
apply for leave keyed by their staff record, have WOF openings, and see the
same attendance/fine screens. Teachers keep their teacher_id on leave rows so
scheduling still blocks their lectures.
"""

import uuid
from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models.auth_models import User
from app.modules.auth.services.auth_service import hash_password
from app.modules.auth.services.token_service import create_access_token
from app.modules.staff.models.staff_models import Department, Staff
from app.modules.teacher.models.teacher_models import (
    LeaveTypeQuota,
    Teacher,
    TeacherLeave,
)
from app.modules.teacher.repositories import teacher_repository
from app.modules.teacher_portal.services import (
    leave_service,
    leave_settings_service,
    portal_service,
    wof_service,
)

BRANCH = uuid.UUID("00000000-0000-0000-0000-000000000001")
USER = uuid.UUID("00000000-0000-0000-0000-000000000100")


async def _dept(db: AsyncSession, name: str, lo: int) -> Department:
    d = Department(branch_id=BRANCH, name=name, id_range_start=lo, id_range_end=lo + 999)
    db.add(d)
    await db.commit()
    return d


async def _staff(db: AsyncSession, dept: Department, emp: str, **kw) -> Staff:
    s = Staff(branch_id=BRANCH, emp_code=emp, first_name=f"S{emp}", last_name="Patil",
              department_id=dept.id, weekly_off_days="6", **kw)
    db.add(s)
    await db.commit()
    return s


async def _admin_cookie(client) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": "admin@test.com", "password": "Admin123!"})
    return {"access_token": r.cookies["access_token"]}


def _next_workday(offset: int = 2) -> date:
    d = date.today() + timedelta(days=offset)
    while d.weekday() == 6:
        d += timedelta(days=1)
    return d


# ── accounts ─────────────────────────────────────────────────────────────────

async def test_accounts_cover_every_department(db_session: AsyncSession, seed_data, client):
    hk = await _dept(db_session, "Housekeeping", 94000)
    sec = await _dept(db_session, "Security", 95000)
    tch = await _dept(db_session, "MSA-Teachers", 91000)
    await _staff(db_session, hk, "94001")
    await _staff(db_session, sec, "95001")
    await _staff(db_session, tch, "91001", staff_type="TEACHING")
    cookie = await _admin_cookie(client)

    # Listed before any account exists, with department + "none".
    r = await client.get("/api/v1/admin/teacher-accounts",
                         params={"branch_id": str(BRANCH)}, cookies=cookie)
    assert r.status_code == 200, r.text
    rows = {x["employee_code"]: x for x in r.json()}
    assert rows["94001"]["status"] == "none" and rows["94001"]["department"] == "Housekeeping"
    assert rows["95001"]["has_account"] is False

    # Create for the selected housekeeping + security staff only.
    ids = [rows["94001"]["staff_id"], rows["95001"]["staff_id"]]
    r = await client.post("/api/v1/admin/teacher-accounts/bulk-create",
                          params={"branch_id": str(BRANCH)}, json={"staff_ids": ids}, cookies=cookie)
    assert r.status_code == 200, r.text
    assert {c["employee_code"] for c in r.json()["created"]} == {"94001", "95001"}

    u = (await db_session.execute(select(User).where(User.username == "94001"))).scalar_one()
    assert u.email == "94001@staff.local" and u.must_change_password

    # Department filter.
    r = await client.get("/api/v1/admin/teacher-accounts",
                         params={"branch_id": str(BRANCH), "department_id": str(sec.id)},
                         cookies=cookie)
    assert [x["employee_code"] for x in r.json()] == ["95001"]
    assert r.json()[0]["status"] == "must_change_password"

    # The teacher was not selected, so still has no account.
    r = await client.get("/api/v1/admin/teacher-accounts",
                         params={"branch_id": str(BRANCH), "status": "none"}, cookies=cookie)
    assert [x["employee_code"] for x in r.json()] == ["91001"]


async def test_profile_flags_non_teaching(db_session: AsyncSession, seed_data):
    hk = await _dept(db_session, "Housekeeping", 94000)
    s = await _staff(db_session, hk, "94002")
    p = await portal_service.profile(db_session, s.id)
    assert p["is_teaching"] is False and p["department"] == "Housekeeping"

    t = Teacher(branch_id=BRANCH, first_name="Asha", last_name="Rao")
    db_session.add(t)
    await db_session.flush()
    ts = await _staff(db_session, hk, "91002", linked_teacher_id=t.id)
    assert (await portal_service.profile(db_session, ts.id))["is_teaching"] is True


# ── leave ────────────────────────────────────────────────────────────────────

async def test_non_teaching_leave_apply_balance_approve(db_session: AsyncSession, seed_data):
    sec = await _dept(db_session, "Security", 95000)
    s = await _staff(db_session, sec, "95002")
    db_session.add(LeaveTypeQuota(branch_id=BRANCH, year=date.today().year,
                                  leave_type="casual", quota_days=10))
    await db_session.flush()
    d = _next_workday()
    row = await leave_service.apply_leave(
        db_session, staff_id=s.id, user_id=USER, leave_type="casual",
        start_date=d, end_date=d, half_day=False, reason="family",
    )
    assert row["status"] == "pending" and row["days"] == 1.0
    lv = (await db_session.execute(select(TeacherLeave).where(TeacherLeave.id == row["id"]))).scalar_one()
    assert lv.staff_id == s.id and lv.teacher_id is None

    bal = await leave_service.balance(db_session, s.id, d.year)
    casual = next(t for t in bal["types"] if t["leave_type"] == "casual")
    assert casual["pending"] == 1.0 and casual["available"] == 9.0

    mine = await leave_service.my_leaves(db_session, s.id)
    assert [m["id"] for m in mine] == [row["id"]]

    # Overlap blocked.
    with pytest.raises(HTTPException) as e:
        await leave_service.apply_leave(
            db_session, staff_id=s.id, user_id=USER, leave_type="casual",
            start_date=d, end_date=d, half_day=False, reason=None,
        )
    assert e.value.status_code == 409

    reqs = await leave_service.list_requests(db_session, branch_id=BRANCH, status_filter="pending")
    mine_req = next(r for r in reqs if r["id"] == row["id"])
    assert mine_req["name"] == "S95002 Patil" and mine_req["department"] == "Security"
    assert mine_req["employee_code"] == "95002" and mine_req["days"] == 1.0

    out = await leave_service.decide(db_session, leave_id=row["id"], approve=True,
                                     actor_id=USER, branch_id=BRANCH)
    assert out["status"] == "approved"


async def test_non_teaching_cancel_own_only(db_session: AsyncSession, seed_data):
    hk = await _dept(db_session, "Housekeeping", 94000)
    a = await _staff(db_session, hk, "94003")
    b = await _staff(db_session, hk, "94004")
    d = _next_workday(3)
    row = await leave_service.apply_leave(
        db_session, staff_id=a.id, user_id=USER, leave_type="lwp",
        start_date=d, end_date=d, half_day=False, reason=None,
    )
    with pytest.raises(HTTPException) as e:
        await leave_service.cancel_leave(db_session, staff_id=b.id, leave_id=row["id"], user_id=USER)
    assert e.value.status_code == 404
    await leave_service.cancel_leave(db_session, staff_id=a.id, leave_id=row["id"], user_id=USER)


async def test_teacher_leave_still_blocks_scheduling(db_session: AsyncSession, seed_data):
    tch = await _dept(db_session, "MSA-Teachers", 91000)
    t = Teacher(branch_id=BRANCH, first_name="Asha", last_name="Rao")
    db_session.add(t)
    await db_session.flush()
    s = await _staff(db_session, tch, "91003", linked_teacher_id=t.id, staff_type="TEACHING")
    d = _next_workday()
    row = await leave_service.apply_leave(
        db_session, staff_id=s.id, user_id=USER, leave_type="lwp",
        start_date=d, end_date=d, half_day=False, reason=None,
    )
    lv = (await db_session.execute(select(TeacherLeave).where(TeacherLeave.id == row["id"]))).scalar_one()
    assert lv.staff_id == s.id and lv.teacher_id == t.id
    await leave_service.decide(db_session, leave_id=row["id"], approve=True,
                               actor_id=USER, branch_id=BRANCH)
    assert await teacher_repository.teacher_on_leave(db_session, t.id, d) is True


async def test_legacy_teacher_only_leave_still_visible(db_session: AsyncSession, seed_data):
    """Rows keyed only by teacher_id (admin-entered from the schedule screen)
    still show in the teacher's own list and the admin queue."""
    tch = await _dept(db_session, "MSA-Teachers", 91000)
    t = Teacher(branch_id=BRANCH, first_name="Asha", last_name="Rao")
    db_session.add(t)
    await db_session.flush()
    s = await _staff(db_session, tch, "91004", linked_teacher_id=t.id)
    d = _next_workday()
    db_session.add(TeacherLeave(teacher_id=t.id, branch_id=BRANCH, start_date=d, end_date=d))
    await db_session.flush()
    assert len(await leave_service.my_leaves(db_session, s.id)) == 1
    reqs = await leave_service.list_requests(db_session, branch_id=BRANCH)
    assert reqs[0]["name"] == "S91004 Patil" and reqs[0]["department"] == "MSA-Teachers"


# ── WOF ──────────────────────────────────────────────────────────────────────

async def test_wof_opening_for_non_teaching(db_session: AsyncSession, seed_data):
    sec = await _dept(db_session, "Security", 95000)
    s = await _staff(db_session, sec, "95003")
    await leave_settings_service.set_wof_opening(
        db_session, branch_id=BRANCH, staff_id=s.id,
        opening_balance=4, as_of_date=date(2026, 11, 30), user_id=USER,
    )
    bal = await wof_service.balance(db_session, s)
    assert bal is not None and bal["opening"] == 4
    rows = await leave_settings_service.list_wof(db_session, BRANCH)
    mine = next(r for r in rows if r["emp_code"] == "95003")
    assert mine["department"] == "Security" and mine["opening_balance"] == 4

    # Update in place (no duplicate row).
    await leave_settings_service.set_wof_opening(
        db_session, branch_id=BRANCH, staff_id=s.id,
        opening_balance=6, as_of_date=date(2026, 11, 30), user_id=USER,
    )
    assert (await wof_service.balance(db_session, s))["opening"] == 6


# ── API: a non-teaching portal login end to end ──────────────────────────────

async def test_non_teaching_portal_api(db_session: AsyncSession, seed_data, client):
    hk = await _dept(db_session, "Housekeeping", 94000)
    s = await _staff(db_session, hk, "94005")
    u = User(email="94005@staff.local", password_hash=hash_password("x"),
             first_name="S94005", last_name="Patil", username="94005", staff_id=s.id,
             primary_branch_id=BRANCH)
    db_session.add(u)
    await db_session.commit()
    cookie = {"access_token": create_access_token(u.id, ["teacher_portal"], BRANCH)}

    r = await client.get("/api/v1/me/profile", cookies=cookie)
    assert r.status_code == 200 and r.json()["is_teaching"] is False

    r = await client.get("/api/v1/me/leave-balance", cookies=cookie)
    assert r.status_code == 200, r.text

    d = _next_workday(4)
    r = await client.post("/api/v1/me/leaves", cookies=cookie, json={
        "leave_type": "lwp", "start_date": d.isoformat(), "end_date": d.isoformat(),
        "half_day": False, "reason": "wedding",
    })
    assert r.status_code == 201, r.text
    r = await client.get("/api/v1/me/leaves", cookies=cookie)
    assert r.status_code == 200 and len(r.json()) == 1

    # Still fenced off the rest of the app.
    r = await client.get("/api/v1/students", cookies=cookie)
    assert r.status_code == 403
