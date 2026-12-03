"""Performance suite slice 2 — Compiled Rank List (PRD §4)."""

import io
import uuid

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import select

from app.modules.analytics.services import compiled_rank_export as cexport
from app.modules.analytics.services import compiled_rank_service as crs
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.tests.models.test_models import StudentMark
from tests.test_performance_analytics import ADMIN, BRANCH, _cookie, _seed


def _teacher(seed_data, uid=None):
    return pol.PerfScope(False, frozenset({seed_data["batch"].id}), uid or seed_data["teacher_user"].id)


async def test_preview_reproduces_prd_option_b(db_session, seed_data):
    ids, tests, void = await _seed(db_session, seed_data)
    res = await crs.preview(db_session, ADMIN, BRANCH, seed_data["batch"].id,
                            [t.id for t in tests] + [void.id], None)
    assert res["mode"] == "B" and res["mode_label"].startswith("Absent Mode: B")
    assert [(r["name"], r["rank"]) for r in res["overall"]] == [
        ("Diya", 1), ("Aarav", 2), ("Bhavna", 3), ("Esha", 4), ("Farhan", 5), ("Chirag", 6),
    ]
    bhavna = res["overall"][2]
    assert (bhavna["total"], bhavna["max_applicable"], bhavna["pct"]) == (225, 300, 75.0)
    assert bhavna["cells"][1] == {"state": "AB"}
    assert [e["name"] for e in res["excluded_tests"]] == ["FPT void"]  # everyone absent
    assert len(res["tests"]) == 4


async def test_admin_can_switch_to_option_a_teacher_cannot(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    tids = [t.id for t in tests]
    res = await crs.preview(db_session, ADMIN, BRANCH, seed_data["batch"].id, tids, "A")
    assert [r["name"] for r in res["overall"]] == ["Diya", "Aarav", "Farhan", "Bhavna", "Esha", "Chirag"]
    assert res["mode_source"] == "list"
    with pytest.raises(HTTPException) as e:
        await crs.preview(db_session, _teacher(seed_data), BRANCH, seed_data["batch"].id, tids, "A")
    assert e.value.status_code == 403
    # a teacher may generate with the batch's own mode
    ok = await crs.preview(db_session, _teacher(seed_data), BRANCH, seed_data["batch"].id, tids, "B")
    assert ok["overall"][0]["name"] == "Diya"


async def test_validation(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    with pytest.raises(HTTPException) as e:
        await crs.preview(db_session, ADMIN, BRANCH, seed_data["batch"].id, [tests[0].id], None)
    assert e.value.status_code == 422 and "at least 2" in e.value.detail
    with pytest.raises(HTTPException) as e:
        await crs.preview(db_session, ADMIN, BRANCH, seed_data["batch_b"].id, [t.id for t in tests], None)
    assert e.value.status_code == 422 and "belong to this batch" in e.value.detail
    with pytest.raises(HTTPException) as e:
        await crs.preview(db_session, _teacher(seed_data), BRANCH, seed_data["batch_b"].id, [t.id for t in tests], None)
    assert e.value.status_code == 403


async def test_min_attendance_unranks(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    await pol.save_policy(db_session, BRANCH, seed_data["batch"].id, {"min_rank_attendance_pct": 60}, ADMIN.user_id)
    res = await crs.preview(db_session, ADMIN, BRANCH, seed_data["batch"].id, [t.id for t in tests], None)
    last = res["overall"][-1]
    assert last["name"] == "Chirag" and last["status"] == "UNRANKED" and last["rank"] is None
    assert "2/4" in last["remarks"]


async def test_save_snapshot_data_changed_regenerate(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    saved = await crs.save(db_session, ADMIN, BRANCH, seed_data["batch"].id, [t.id for t in tests], None, "CET B1 - Nov")
    await db_session.commit()
    assert saved["status"]["data_changed"] is False and saved["status"]["mode_differs"] is False
    assert saved["result"]["overall"][0]["name"] == "Diya"

    # Farhan's Tests 3 and 4 are corrected to 100: 315/400 = 78.75% -> rank 3.
    for t in (tests[2], tests[3]):
        m = (await db_session.execute(select(StudentMark).where(
            StudentMark.student_id == ids["Farhan"], StudentMark.test_id == t.id))).scalar_one()
        m.marks_obtained = 100.0
    await db_session.commit()

    again = await crs.get(db_session, ADMIN, BRANCH, saved["id"])
    assert again["status"]["data_changed"] is True
    assert set(again["status"]["changed_tests"]) == {str(tests[2].id), str(tests[3].id)}
    assert again["result"]["overall"][4]["name"] == "Farhan"  # snapshot unchanged

    preview = await crs.regenerate(db_session, ADMIN, BRANCH, saved["id"], apply=False)
    farhan = next(c for c in preview["changes"] if c["name"] == "Farhan")
    assert (farhan["old_rank"], farhan["new_rank"], farhan["new_pct"]) == (5, 3, 78.75)
    assert (await crs.get(db_session, ADMIN, BRANCH, saved["id"]))["status"]["data_changed"] is True

    await crs.regenerate(db_session, ADMIN, BRANCH, saved["id"], apply=True)
    await db_session.commit()
    after = await crs.get(db_session, ADMIN, BRANCH, saved["id"])
    assert after["status"]["data_changed"] is False
    assert next(r for r in after["result"]["overall"] if r["name"] == "Farhan")["rank"] == 3


async def test_mode_snapshot_banner_and_removed_test(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    saved = await crs.save(db_session, ADMIN, BRANCH, seed_data["batch"].id, [t.id for t in tests], None, "Nov list")
    await pol.save_policy(db_session, BRANCH, seed_data["batch"].id, {"absent_mode": "A"}, ADMIN.user_id)
    tests[0].is_deleted = True
    await db_session.commit()
    got = await crs.get(db_session, ADMIN, BRANCH, saved["id"])
    assert got["mode"] == "B" and got["status"]["mode_differs"] is True and got["status"]["current_mode"] == "A"
    assert got["status"]["removed_tests"] == [str(tests[0].id)]
    # regenerate keeps the list's own mode (B) and drops the removed test
    regen = await crs.regenerate(db_session, ADMIN, BRANCH, saved["id"], apply=False)
    assert regen["result"]["mode"] == "B" and len(regen["result"]["tests"]) == 3


async def test_delete_permissions_and_teacher_visibility(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    tids = [t.id for t in tests]
    admin_list = await crs.save(db_session, ADMIN, BRANCH, seed_data["batch"].id, tids, None, "Admin list")
    teacher = _teacher(seed_data)
    mine = await crs.save(db_session, teacher, BRANCH, seed_data["batch"].id, tids, None, "Teacher list")
    assert mine["can_delete"] is True
    assert (await crs.get(db_session, teacher, BRANCH, admin_list["id"]))["can_delete"] is False
    with pytest.raises(HTTPException) as e:
        await crs.delete(db_session, teacher, BRANCH, admin_list["id"])
    assert e.value.status_code == 403
    await crs.delete(db_session, teacher, BRANCH, mine["id"])
    other = pol.PerfScope(False, frozenset({seed_data["batch_b"].id}), uuid.uuid4())
    assert await crs.list_saved(db_session, other, BRANCH, None) == []
    with pytest.raises(HTTPException) as e:
        await crs.get(db_session, other, BRANCH, admin_list["id"])
    assert e.value.status_code == 403
    names = [r["name"] for r in await crs.list_saved(db_session, ADMIN, BRANCH, None)]
    assert names == ["Admin list"]
    dup = await crs.duplicate(db_session, ADMIN, BRANCH, admin_list["id"])
    assert dup["name"] == "Admin list (copy)" and dup["result"] == admin_list["result"]
    renamed = await crs.rename(db_session, ADMIN, BRANCH, dup["id"], "Nov final")
    assert renamed["name"] == "Nov final"


async def test_exports_carry_mode_label(db_session, seed_data, monkeypatch):
    ids, tests, _ = await _seed(db_session, seed_data)
    res = await crs.preview(db_session, ADMIN, BRANCH, seed_data["batch"].id, [t.id for t in tests], None)
    wb = load_workbook(io.BytesIO(cexport.xlsx(res, "CET B1 - Nov")))
    assert wb.sheetnames == ["Overall", "Parameters"]
    ov = wb["Overall"]
    assert ov["A2"].value.startswith("Absent Mode: B")
    header = [c.value for c in ov[5]]
    assert header[:4] == ["Rank", "Student", "Roll", "Test 1 (/100)"] and "Average %" in header
    first = [c.value for c in ov[6]]
    assert first[0] == 1 and first[1] == "Diya"
    bhavna = [c.value for c in ov[8]]
    assert bhavna[4] == "AB"
    params = {r[0].value: r[1].value for r in wb["Parameters"].iter_rows(min_row=1, max_row=11)}
    assert params["Absent mode"].startswith("Absent Mode: B")

    doc = cexport.html_doc(res, brand="Matrix", list_name="CET B1 - Nov")
    assert "Absent Mode: B" in doc and "class='ab'>AB<" in doc

    captured = {}

    async def fake_render(html_doc, landscape=False):
        captured["landscape"] = landscape
        return b"%PDF-1.4"

    monkeypatch.setattr(cexport, "render_html_to_pdf", fake_render)
    assert (await cexport.pdf(res, brand="Matrix")).startswith(b"%PDF")
    assert captured["landscape"] is False


async def test_api_flow(db_session, seed_data, client):
    ids, tests, _ = await _seed(db_session, seed_data)
    cookie = _cookie(seed_data["admin_user"].id, ["super_admin"])
    p = {"branch_id": str(BRANCH)}
    bid = str(seed_data["batch"].id)
    r = await client.get(f"/api/v1/performance/batches/{bid}/tests",
                         params={**p, "date_from": "2026-11-01", "date_to": "2026-11-30"}, cookies=cookie)
    picker = r.json()
    assert len(picker) == 5 and sum(1 for t in picker if t["void_reason"]) == 1
    body = {"batch_id": bid, "test_ids": [str(t.id) for t in tests], "name": "API list"}
    r = await client.post("/api/v1/performance/compiled", params=p, json=body, cookies=cookie)
    assert r.status_code == 200, r.text
    lid = r.json()["id"]
    r = await client.get(f"/api/v1/performance/compiled/{lid}/export", params={**p, "format": "xlsx"}, cookies=cookie)
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('API_list.xlsx"')
    r = await client.post("/api/v1/performance/compiled/preview/export", params={**p, "format": "xlsx"},
                          json=body, cookies=cookie)
    assert r.status_code == 200
    assert (await client.delete(f"/api/v1/performance/compiled/{lid}", params=p, cookies=cookie)).status_code == 204
    assert (await client.get("/api/v1/performance/compiled", params=p, cookies=cookie)).json() == []
