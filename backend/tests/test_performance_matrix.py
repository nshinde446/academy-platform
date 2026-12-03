"""Performance suite slice 4 — MATRIX competition (PRD §6)."""

import uuid
from datetime import date

import pytest
from fastapi import HTTPException

from app.modules.analytics.services import matrix_export
from app.modules.analytics.services import matrix_service as mx
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.student.models.student_models import Student, StudentBatchMapping
from tests.test_performance_analytics import ADMIN, BRANCH, _cookie, _seed

NOV = date(2026, 11, 1)


# ── pure rules ──────────────────────────────────────────────────────────────


def test_plan_sizes():
    assert mx.plan_sizes(20, 5, False) == [5, 5, 5, 5]
    assert mx.plan_sizes(23, 5, False) == [5, 5, 5, 5, 3]
    assert mx.plan_sizes(21, 5, False) is None
    assert mx.plan_sizes(21, 5, True) == [6, 5, 5, 5]
    assert mx.plan_sizes(22, 5, True) is None
    assert mx.plan_sizes(26, 10, False) == [10, 10, 6]
    assert mx.plan_sizes(25, 10, False) is None


def test_layout_issues_say_exactly_what_to_fix():
    assert mx.layout_issues([5, 5, 3], 0, 5, False) == []
    issues = mx.layout_issues([5, 4, 4], 2, 5, False)
    assert "2 students are not in a group yet." in issues
    assert any("Only one group may have fewer than 5 members (2 do: sizes 4, 4)" in i for i in issues)
    assert any("at least 3 members" in i for i in mx.layout_issues([5, 2], 0, 5, False))
    assert any("Only one group may have 6" in i for i in mx.layout_issues([6, 6, 5], 0, 5, True))
    assert any("more than 5 members" in i for i in mx.layout_issues([6, 5], 0, 5, False))
    assert any("allow one group of 6" in i for i in mx.layout_issues([5, 5, 5, 6], 0, 5, False))


def test_names_and_snake_fill():
    assert mx.validate_name("  Thunder   Tigers ") == "Thunder Tigers"
    for bad in ("TT", "x" * 31, "Stupid Squad"):
        with pytest.raises(HTTPException):
            mx.validate_name(bad)
    ids = [uuid.uuid4() for _ in range(13)]
    groups = mx.snake_fill(ids, [5, 5, 3])
    assert [len(g) for g in groups] == [5, 5, 3]
    assert ids[0] in groups[0] and ids[1] in groups[1] and ids[2] in groups[2]
    assert len(mx.NAME_POOL) == 40


# ── DB flows ────────────────────────────────────────────────────────────────


async def _comp(db, seed_data, **kw):
    out = await mx.create(db, ADMIN, BRANCH, {"batch_id": seed_data["batch"].id, "month": NOV, **kw})
    await db.commit()
    return out


async def _prd_groups(db, ids, cid, scope=ADMIN):
    layout = [
        {"name": "Thunder Tigers", "emoji": "🐯", "student_ids": [ids["Aarav"], ids["Chirag"], ids["Farhan"]]},
        {"name": "Brain Blasters", "emoji": "🧠", "student_ids": [ids["Diya"], ids["Bhavna"], ids["Esha"]]},
    ]
    out = await mx.save_groups(db, scope, BRANCH, cid, layout)
    await db.commit()
    return out


async def test_create_rules(db_session, seed_data):
    await _seed(db_session, seed_data)
    c = await _comp(db_session, seed_data)
    assert c["state"] == "DRAFT" and c["absent_mode"] == "B" and c["min_participation_pct"] == 60
    assert c["name"] == "MATRIX — November 2026" and (c["start_date"], c["end_date"]) == (NOV, date(2026, 11, 30))
    assert len(c["unassigned"]) == 6 and len(c["name_pool"]) == 40
    with pytest.raises(HTTPException) as e:
        await _comp(db_session, seed_data)
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:   # batch_b has no students
        await mx.create(db_session, ADMIN, BRANCH, {"batch_id": seed_data["batch_b"].id, "month": NOV})
    assert e.value.status_code == 422 and "at least 5" in e.value.detail
    teacher = pol.PerfScope(False, frozenset({seed_data["batch"].id}), seed_data["teacher_user"].id)
    with pytest.raises(HTTPException) as e:
        await mx.create(db_session, teacher, BRANCH, {"batch_id": seed_data["batch"].id, "month": date(2026, 12, 1)})
    assert e.value.status_code == 403


async def test_prd_leaderboard_option_b_and_a(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    c = await _comp(db_session, seed_data)
    out = await _prd_groups(db_session, ids, c["id"])
    lb = out["leaderboard"]
    assert lb["formula"].startswith("Option B: group score = total marks earned in attended tests")
    assert [t["name"] for t in lb["tests"]] == ["Test 1", "Test 2", "Test 3", "Test 4"]   # void test excluded
    bb, tt = lb["rows"]
    assert (bb["name"], bb["rank"], bb["score"]) == ("Brain Blasters", 1, 79.6)
    assert (tt["name"], tt["rank"], tt["score"]) == ("Thunder Tigers", 2, 68.5)
    assert (tt["attended_slots"], tt["total_slots"], tt["participation_pct"], tt["eligible"]) == (10, 12, 83.3, True)
    chirag = next(m for m in tt["members"] if m["name"] == "Chirag")
    assert [x["state"] for x in chirag["cells"]] == ["OK", "OK", "AB", "AB"]
    assert lb["winners"] == [bb["group_id"]]
    assert out["issues"] and any("fewer than 5" in i for i in out["issues"])

    a = await mx.update_settings(db_session, ADMIN, BRANCH, c["id"], {"absent_mode": "A"})
    rows = {r["name"]: r for r in a["leaderboard"]["rows"]}
    assert (rows["Thunder Tigers"]["score"], rows["Brain Blasters"]["score"]) == (685, 796)
    assert a["mode_source"] == "competition"
    assert a["leaderboard"]["participation_min"] is None


async def test_leaver_excluded_from_leave_date(db_session, seed_data):
    ids, _, _ = await _seed(db_session, seed_data)
    c = await _comp(db_session, seed_data, absent_mode="A")
    await _prd_groups(db_session, ids, c["id"])
    farhan = await db_session.get(Student, ids["Farhan"])
    farhan.cancelled_at = date(2026, 11, 15)    # left mid-month: Tests 3 and 4 no longer count
    await db_session.commit()
    got = await mx.get(db_session, ADMIN, BRANCH, c["id"])
    tt = next(r for r in got["leaderboard"]["rows"] if r["name"] == "Thunder Tigers")
    assert tt["score"] == 335 + 115 + 115
    f = next(m for m in tt["members"] if m["name"] == "Farhan")
    assert [x["state"] for x in f["cells"]] == ["OK", "OK", "NA", "NA"] and f["left_on"] == date(2026, 11, 15)


async def test_lock_rules_mode_lock_unlock_guard(db_session, seed_data):
    ids, _, _ = await _seed(db_session, seed_data)
    c = await _comp(db_session, seed_data)
    await _prd_groups(db_session, ids, c["id"])
    with pytest.raises(HTTPException) as e:
        await mx.lock(db_session, ADMIN, BRANCH, c["id"])
    assert e.value.status_code == 422 and "fewer than 5" in e.value.detail
    # 6 students, size 5: valid only as one group of 6 with the admin's +1 option
    await mx.update_settings(db_session, ADMIN, BRANCH, c["id"], {"allow_plus_one": True})
    sugg = await mx.suggest_groups(db_session, ADMIN, BRANCH, c["id"])
    assert [len(g["student_ids"]) for g in sugg["groups"]] == [6] and sugg["based_on_tests"] == 0
    await mx.save_groups(db_session, ADMIN, BRANCH, c["id"],
                         [{"name": g["name"], "student_ids": g["student_ids"]} for g in sugg["groups"]])
    locked = await mx.lock(db_session, ADMIN, BRANCH, c["id"])
    await db_session.commit()
    assert locked["state"] == "ACTIVE" and locked["can_edit_groups"] is False
    with pytest.raises(HTTPException) as e:
        await mx.update_settings(db_session, ADMIN, BRANCH, c["id"], {"absent_mode": "A"})
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:   # November tests already count
        await mx.unlock(db_session, ADMIN, BRANCH, c["id"])
    assert e.value.status_code == 409 and "already count" in e.value.detail
    with pytest.raises(HTTPException) as e:
        await mx.save_groups(db_session, ADMIN, BRANCH, c["id"], [])
    assert e.value.status_code == 409


async def test_save_groups_hard_errors(db_session, seed_data):
    ids, _, _ = await _seed(db_session, seed_data)
    c = await _comp(db_session, seed_data)
    for layout, msg in (
        ([{"name": "Alpha Team", "student_ids": [ids["Diya"]]}, {"name": "alpha team", "student_ids": []}], "named"),
        ([{"name": "Alpha Team", "student_ids": [ids["Diya"]]}, {"name": "Beta Team", "student_ids": [ids["Diya"]]}], "only one group"),
        ([{"name": "Alpha Team", "student_ids": [uuid.uuid4()]}], "in this batch"),
    ):
        with pytest.raises(HTTPException) as e:
            await mx.save_groups(db_session, ADMIN, BRANCH, c["id"], layout)
        assert msg in e.value.detail
    # regrouping keeps one member row per student (soft delete / revive in place)
    await _prd_groups(db_session, ids, c["id"])
    out = await mx.save_groups(db_session, ADMIN, BRANCH, c["id"],
                               [{"name": "Solo Squad", "student_ids": [ids["Diya"]]}])
    assert [g["name"] for g in out["groups"]] == ["Solo Squad"] and len(out["unassigned"]) == 5
    out = await _prd_groups(db_session, ids, c["id"])
    assert sorted(len(g["members"]) for g in out["groups"]) == [3, 3] and out["unassigned"] == []
    assert "Thunder Tigers" not in out["name_pool"]


async def test_close_winner_history_reopen_certificate(db_session, seed_data, monkeypatch):
    ids, _, _ = await _seed(db_session, seed_data)
    c = await _comp(db_session, seed_data)
    await _prd_groups(db_session, ids, c["id"])
    row = await mx._comp(db_session, ADMIN, BRANCH, c["id"])
    row.state = "ACTIVE"   # PRD's illustrative groups of 3 can't pass the real size rule
    await db_session.commit()
    teacher = pol.PerfScope(False, frozenset({seed_data["batch"].id}), seed_data["teacher_user"].id)
    closed = await mx.close(db_session, teacher, BRANCH, c["id"])
    await db_session.commit()
    assert closed["state"] == "CLOSED"
    [w] = closed["winners"]
    assert w["name"] == "Brain Blasters" and w["score"] == 79.6
    assert sorted(m["name"] for m in w["members"]) == ["Bhavna", "Diya", "Esha"]
    assert closed["leaderboard"]["rows"][0]["name"] == "Brain Blasters"   # frozen result
    hist = [x for x in await mx.list_competitions(db_session, ADMIN, BRANCH) if x["state"] == "CLOSED"]
    assert hist[0]["winners"][0]["name"] == "Brain Blasters"

    doc = matrix_export.certificate_html(closed, w, brand="Matrix Science Academy")
    assert "Brain Blasters" in doc and "79.60%" in doc and "November 2026" in doc and "Diya" in doc

    with pytest.raises(HTTPException) as e:
        await mx.reopen(db_session, teacher, BRANCH, c["id"], "wrong marks uploaded")
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        await mx.reopen(db_session, ADMIN, BRANCH, c["id"], "oops")
    assert e.value.status_code == 422
    again = await mx.reopen(db_session, ADMIN, BRANCH, c["id"], "Test 4 marks corrected")
    assert again["state"] == "ACTIVE" and again["winners"] == []


async def test_late_joiner_counts_from_today(db_session, seed_data):
    ids, _, _ = await _seed(db_session, seed_data)
    c = await _comp(db_session, seed_data)
    await _prd_groups(db_session, ids, c["id"])
    row = await mx._comp(db_session, ADMIN, BRANCH, c["id"])
    row.state = "ACTIVE"
    new = Student(id=uuid.uuid4(), branch_id=BRANCH, academic_year_id=seed_data["academic_year"].id,
                  first_name="Gauri", last_name="", enrollment_number="R-Gau", status="active", is_deleted=False)
    db_session.add(new)
    db_session.add(StudentBatchMapping(student_id=new.id, batch_id=seed_data["batch"].id, branch_id=BRANCH,
                                       status="active", is_deleted=False))
    await db_session.commit()
    got = await mx.get(db_session, ADMIN, BRANCH, c["id"])
    assert [u["name"] for u in got["unassigned"]] == ["Gauri"] and got["issues"] == []
    tt = next(g for g in got["groups"] if g["name"] == "Thunder Tigers")
    out = await mx.add_late_joiner(db_session, ADMIN, BRANCH, c["id"], tt["id"], new.id)
    row = next(r for r in out["leaderboard"]["rows"] if r["name"] == "Thunder Tigers")
    g = next(m for m in row["members"] if m["name"] == "Gauri")
    assert g["counts_from"] is not None and g["conducted"] == 0       # November tests don't count for her
    assert row["score"] == 68.5
    with pytest.raises(HTTPException) as e:
        await mx.add_late_joiner(db_session, ADMIN, BRANCH, c["id"], tt["id"], new.id)
    assert e.value.status_code == 409


async def test_scope(db_session, seed_data):
    ids, _, _ = await _seed(db_session, seed_data)
    c = await _comp(db_session, seed_data)
    outsider = pol.PerfScope(False, frozenset({seed_data["batch_b"].id}), uuid.uuid4())
    teacher = pol.PerfScope(False, frozenset({seed_data["batch"].id}), seed_data["teacher_user"].id)
    with pytest.raises(HTTPException) as e:
        await mx.get(db_session, outsider, BRANCH, c["id"])
    assert e.value.status_code == 403
    assert await mx.list_competitions(db_session, outsider, BRANCH) == []
    out = await _prd_groups(db_session, ids, c["id"], scope=teacher)   # teachers build groups
    assert len(out["groups"]) == 2
    for fn in (lambda: mx.update_settings(db_session, teacher, BRANCH, c["id"], {"name": "x"}),
               lambda: mx.delete(db_session, teacher, BRANCH, c["id"])):
        with pytest.raises(HTTPException) as e:
            await fn()
        assert e.value.status_code == 403


async def test_api_flow(db_session, seed_data, client, monkeypatch):
    ids, _, _ = await _seed(db_session, seed_data)
    cookie = _cookie(seed_data["admin_user"].id, ["super_admin"])
    p = {"branch_id": str(BRANCH)}
    r = await client.post("/api/v1/performance/matrix", params=p, cookies=cookie,
                          json={"batch_id": str(seed_data["batch"].id), "month": "2026-11-01", "group_size": 5})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    r = await client.put(f"/api/v1/performance/matrix/{cid}/groups", params=p, cookies=cookie, json={"groups": [
        {"name": "Thunder Tigers", "student_ids": [str(ids[n]) for n in ("Aarav", "Chirag", "Farhan")]},
        {"name": "Brain Blasters", "student_ids": [str(ids[n]) for n in ("Diya", "Bhavna", "Esha")]},
    ]})
    assert r.status_code == 200, r.text
    assert r.json()["leaderboard"]["rows"][0]["name"] == "Brain Blasters"
    r = await client.post(f"/api/v1/performance/matrix/{cid}/lock", params=p, cookies=cookie)
    assert r.status_code == 422
    r = await client.get(f"/api/v1/performance/matrix/{cid}/certificate", params=p, cookies=cookie)
    assert r.status_code == 409
    assert len((await client.get("/api/v1/performance/matrix", params=p, cookies=cookie)).json()) == 1
    assert (await client.delete(f"/api/v1/performance/matrix/{cid}", params=p, cookies=cookie)).status_code == 204
