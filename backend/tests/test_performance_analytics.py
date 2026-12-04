"""Performance suite slice 1 — Module 1 analytics, policy, scope (DB + API).

Seeds the PRD §12 batch (6 students, 4 x 100-mark tests) plus a void test
(everyone absent = results not uploaded) and a subject-split test.
"""

import uuid
from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException

from app.modules.analytics.services import performance_policy_service as pol
from app.modules.analytics.services import performance_service as svc
from app.modules.auth.services.token_service import create_access_token
from app.modules.student.models.student_models import Student, StudentBatchMapping
from app.modules.teacher.models.teacher_models import TeacherBatchMapping
from app.modules.tests.models.test_models import StudentMark, Test, TestSubject, TestSubjectMark

BRANCH = uuid.UUID("00000000-0000-0000-0000-000000000001")
AB = None
MARKS = {
    "Aarav": [82, 78, 85, 90],
    "Bhavna": [70, AB, 75, 80],
    "Chirag": [60, 55, AB, AB],
    "Diya": [90, 88, 92, 94],
    "Esha": [AB, 65, 70, 72],
    "Farhan": [55, 60, 58, 62],
}
DATES = [date(2026, 11, 3), date(2026, 11, 10), date(2026, 11, 17), date(2026, 11, 24)]
FROM, TO = date(2026, 11, 1), date(2026, 11, 30)
ADMIN = pol.PerfScope(True, None, uuid.UUID("00000000-0000-0000-0000-000000000100"))


def _dt(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 5, 0, tzinfo=timezone.utc)  # 10:30 IST


async def _seed(db, seed_data):
    batch = seed_data["batch"]
    ay = seed_data["academic_year"]
    ids = {}
    for name in MARKS:
        s = Student(id=uuid.uuid4(), branch_id=BRANCH, academic_year_id=ay.id,
                    first_name=name, last_name="", enrollment_number=f"R-{name[:3]}",
                    status="active", is_deleted=False)
        db.add(s)
        db.add(StudentBatchMapping(student_id=s.id, batch_id=batch.id, branch_id=BRANCH,
                                   status="active", is_deleted=False))
        ids[name] = s.id
    await db.flush()
    tests = []
    for i, d in enumerate(DATES):
        t = Test(name=f"Test {i + 1}", batch_id=batch.id, subject_id=seed_data["subject"].id,
                 branch_id=BRANCH, academic_year_id=ay.id, total_marks=100.0, scheduled_at=_dt(d))
        db.add(t)
        await db.flush()
        tests.append(t)
        for name, row in MARKS.items():
            m = row[i]
            db.add(StudentMark(student_id=ids[name], test_id=t.id, branch_id=BRANCH,
                               academic_year_id=ay.id, marks_obtained=m or 0.0, max_marks=100.0,
                               percentage=m or 0.0, is_absent=m is None))
    # Void test: rows exist but everyone is absent (results not uploaded).
    void = Test(name="FPT void", batch_id=batch.id, subject_id=seed_data["subject"].id,
                branch_id=BRANCH, academic_year_id=ay.id, total_marks=200.0,
                scheduled_at=_dt(date(2026, 11, 20)))
    db.add(void)
    await db.flush()
    for name in MARKS:
        db.add(StudentMark(student_id=ids[name], test_id=void.id, branch_id=BRANCH,
                           academic_year_id=ay.id, marks_obtained=0, max_marks=200,
                           percentage=0, is_absent=True))
    await db.commit()
    return ids, tests, void


async def test_batch_analysis_matches_prd(db_session, seed_data):
    ids, tests, void = await _seed(db_session, seed_data)
    out = await svc.batch_analysis(db_session, ADMIN, BRANCH, seed_data["batch"].id, FROM, TO)
    assert out["policy"]["absent_mode"] == "B"
    assert out["kpis"]["tests"] == 4                        # void test excluded
    assert [w["test_name"] for w in out["warnings"]] == ["FPT void"]
    by = {s["name"]: s for s in out["students"]}
    assert by["Bhavna"]["avg_pct"] == 75.0 and by["Chirag"]["avg_pct"] == 57.5
    assert out["students"][0]["name"] == "Diya"
    assert out["kpis"]["topper"]["name"] == "Diya" and out["kpis"]["lowest"]["name"] == "Chirag"
    t3 = out["tests"][2]
    assert (t3["conducted"], t3["attended"]) == (6, 5)
    assert t3["topper"]["name"] == "Diya" and t3["lowest"]["name"] == "Farhan"
    assert sum(b["count"] for b in out["distribution"]) == 6


async def test_batch_analysis_option_a_counts_absent_as_zero(db_session, seed_data):
    await _seed(db_session, seed_data)
    await pol.save_policy(db_session, BRANCH, seed_data["batch"].id, {"absent_mode": "A"}, ADMIN.user_id)
    out = await svc.batch_analysis(db_session, ADMIN, BRANCH, seed_data["batch"].id, FROM, TO)
    assert out["policy"]["absent_mode"] == "A"
    assert out["policy"]["sources"]["absent_mode"] == "batch"
    by = {s["name"]: s for s in out["students"]}
    assert by["Chirag"]["avg_pct"] == 28.8  # 115 / 400
    t2 = out["tests"][1]  # Bhavna AB -> 0 in the batch average
    assert t2["avg_pct"] == pytest.approx((78 + 0 + 55 + 88 + 65 + 60) / 6, abs=0.05)


async def test_student_profile_chirag(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    out = await svc.student_profile(db_session, ADMIN, BRANCH, ids["Chirag"], FROM, TO)
    t = out["tiles"]
    assert (t["conducted"], t["attended"], t["missed"]) == (4, 2, 2)
    assert t["attendance_pct"] == 50.0 and t["average_pct"] == 57.5
    assert [m["name"] for m in out["missed"]] == ["Test 3", "Test 4"]
    assert [p["pct"] for p in out["trend"]["points"]] == [60.0, 55.0, None, None]
    assert out["trend"]["label"] == "falling"
    ind = out["attendance_vs_marks"]["indicator"]
    assert ind["attendance_band"] == "Low" and ind["marks_trend"] == "falling"
    first = out["tests"][0]
    assert first["batch_rank"] == 4 and first["batch_attended"] == 5  # 90, 82, 70, 60, 55


async def test_student_profile_subject_split(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    t = Test(name="PC split", batch_id=seed_data["batch"].id, subject_id=seed_data["subject"].id,
             branch_id=BRANCH, academic_year_id=seed_data["academic_year"].id,
             total_marks=100.0, scheduled_at=_dt(date(2026, 11, 26)))
    db_session.add(t)
    await db_session.flush()
    db_session.add(TestSubject(test_id=t.id, subject_id=seed_data["subject"].id, branch_id=BRANCH, total_marks=100.0))
    db_session.add(StudentMark(student_id=ids["Diya"], test_id=t.id, branch_id=BRANCH,
                               academic_year_id=seed_data["academic_year"].id, marks_obtained=80,
                               max_marks=100, percentage=80, is_absent=False))
    db_session.add(TestSubjectMark(test_id=t.id, student_id=ids["Diya"], subject_id=seed_data["subject"].id,
                                   branch_id=BRANCH, academic_year_id=seed_data["academic_year"].id,
                                   marks_obtained=80, absent=False))
    await db_session.commit()
    out = await svc.student_profile(db_session, ADMIN, BRANCH, ids["Diya"], FROM, TO)
    assert [s["subject"] for s in out["subjects"]] == ["Physics"]
    assert out["subjects"][0]["avg_pct"] == 80.0
    assert out["tests_without_subject_marks"] == 4


async def test_academy_analysis_admin_only(db_session, seed_data):
    await _seed(db_session, seed_data)
    out = await svc.academy_analysis(db_session, ADMIN, BRANCH, FROM, TO)
    assert out["batches"][0]["batch_name"] == seed_data["batch"].name
    assert out["monthly"][0]["month"] == "2026-11"
    teacher = pol.PerfScope(False, frozenset({seed_data["batch"].id}))
    with pytest.raises(HTTPException) as e:
        await svc.academy_analysis(db_session, teacher, BRANCH, FROM, TO)
    assert e.value.status_code == 403


async def test_policy_precedence_and_validation(db_session, seed_data):
    bid = seed_data["batch"].id
    await pol.save_policy(db_session, BRANCH, None, {"absent_mode": "A", "thresholds": {"ptm_attendance_low": 80}}, ADMIN.user_id)
    eff = await pol.resolve(db_session, BRANCH, bid)
    assert eff.absent_mode == "A" and eff.sources["absent_mode"] == "global"
    assert eff.t("ptm_attendance_low") == 80 and eff.t("attendance_high") == 85
    await pol.save_policy(db_session, BRANCH, bid, {"absent_mode": "B", "priority_subjects": ["maths", " physics "]}, ADMIN.user_id)
    eff = await pol.resolve(db_session, BRANCH, bid)
    assert eff.absent_mode == "B" and eff.priority_subjects == ["Maths", "Physics"]
    eff = await pol.resolve(db_session, BRANCH, bid, override_mode="A", override_source="competition")
    assert eff.absent_mode == "A" and eff.sources["absent_mode"] == "competition"
    await pol.clear_batch_policy(db_session, BRANCH, bid, ADMIN.user_id)
    assert (await pol.resolve(db_session, BRANCH, bid)).absent_mode == "A"
    with pytest.raises(HTTPException):
        await pol.save_policy(db_session, BRANCH, None, {"absent_mode": "C"}, ADMIN.user_id)
    with pytest.raises(HTTPException):
        await pol.save_policy(db_session, BRANCH, None, {"thresholds": {"bogus": 1}}, ADMIN.user_id)


# ── API + scope ─────────────────────────────────────────────────────────────


def _cookie(user_id, roles):
    return {"access_token": create_access_token(user_id, roles, BRANCH)}


async def test_teacher_scope_enforced_on_every_endpoint(db_session, seed_data, client):
    ids, _, _ = await _seed(db_session, seed_data)
    teacher_cookie = _cookie(seed_data["teacher_user"].id, ["teacher"])
    p = {"branch_id": str(BRANCH), "date_from": str(FROM), "date_to": str(TO)}
    bid = seed_data["batch"].id

    # Not assigned to any batch yet -> nothing visible.
    assert (await client.get("/api/v1/performance/batches", params=p, cookies=teacher_cookie)).json() == []
    for url in (f"/api/v1/performance/batches/{bid}", f"/api/v1/performance/students/{ids['Diya']}",
                "/api/v1/performance/academy"):
        r = await client.get(url, params=p, cookies=teacher_cookie)
        assert r.status_code == 403, url
    r = await client.get("/api/v1/performance/students/search", params={**p, "q": "diy"}, cookies=teacher_cookie)
    assert r.json() == []

    db_session.add(TeacherBatchMapping(teacher_id=seed_data["teacher"].id, batch_id=bid, branch_id=BRANCH))
    await db_session.commit()
    r = await client.get(f"/api/v1/performance/batches/{bid}", params=p, cookies=teacher_cookie)
    assert r.status_code == 200 and r.json()["kpis"]["tests"] == 4
    r = await client.get(f"/api/v1/performance/students/{ids['Diya']}", params=p, cookies=teacher_cookie)
    assert r.status_code == 200
    r = await client.get(f"/api/v1/performance/batches/{seed_data['batch_b'].id}", params=p, cookies=teacher_cookie)
    assert r.status_code == 403
    assert (await client.get("/api/v1/performance/academy", params=p, cookies=teacher_cookie)).status_code == 403
    # Teachers may view a batch's mode but never change it.
    r = await client.get("/api/v1/performance/policy", params={**p, "batch_id": str(bid)}, cookies=teacher_cookie)
    assert r.status_code == 200 and r.json()["absent_mode"] == "B"
    r = await client.put("/api/v1/performance/policy/global", params=p, json={"absent_mode": "A"}, cookies=teacher_cookie)
    assert r.status_code == 403


async def test_admin_api_policy_roundtrip(db_session, seed_data, client):
    await _seed(db_session, seed_data)
    admin_cookie = _cookie(seed_data["admin_user"].id, ["super_admin"])
    p = {"branch_id": str(BRANCH)}
    r = await client.put("/api/v1/performance/policy/global", params=p,
                         json={"absent_mode": "A", "min_rank_attendance_pct": 60}, cookies=admin_cookie)
    assert r.status_code == 200
    body = r.json()
    assert body["global"]["absent_mode"] == "A" and body["global"]["min_rank_attendance_pct"] == 60
    bid = str(seed_data["batch"].id)
    r = await client.put(f"/api/v1/performance/policy/batches/{bid}", params=p,
                         json={"absent_mode": "B"}, cookies=admin_cookie)
    assert r.json()["batch_overrides"][0]["effective"]["absent_mode"] == "B"
    r = await client.delete(f"/api/v1/performance/policy/batches/{bid}", params=p, cookies=admin_cookie)
    assert r.json()["batch_overrides"] == []
    r = await client.get("/api/v1/performance/me", params=p, cookies=admin_cookie)
    me = r.json()
    assert me["is_admin"] is True and me["batch_ids"] is None
    assert me["ptm_request_approval"] is False and me["matrix_auto_close_days"] == 3
