"""Performance suite slice 3 — PTM report (PRD §5)."""

import uuid
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.modules.analytics.services import performance_policy_service as pol
from app.modules.analytics.services import ptm_export
from app.modules.analytics.services import ptm_service as ptm
from app.modules.attendance.models.attendance_models import DailyAttendance
from app.modules.teacher.models.teacher_models import TeacherBatchMapping
from app.modules.tests.models.test_models import StudentMark
from tests.test_performance_analytics import ADMIN, BRANCH, DATES, FROM, TO, _cookie, _seed


async def _farhan_class_attendance(db, sid):
    """Weeks of tests 1 and 3: full attendance; weeks of tests 2 and 4: 2 absences."""
    for i, monday in enumerate(DATES):
        for k in range(5):
            absent = i in (1, 3) and k >= 3
            db.add(DailyAttendance(student_id=sid, branch_id=BRANCH, attendance_date=monday + timedelta(days=k),
                                   day_status="ABSENT" if absent else "PRESENT"))
    await db.commit()


async def _gen(db, seed_data, ids, *names, scope=ADMIN):
    out = await ptm.generate(db, scope, BRANCH, seed_data["batch"].id,
                             [ids[n] for n in names] if names else None, FROM, TO)
    await db.commit()
    return out


async def test_red_flag_low_attendance_and_falling_marks(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    [s] = await _gen(db_session, seed_data, ids, "Chirag")
    assert s["flag_color"] == "red" and s["state"] == "GENERATED" and s["code"].startswith("PTM-")
    rep = (await ptm.get(db_session, ADMIN, BRANCH, s["id"]))["report"]
    assert rep["insight"]["code"] == "LOW_ATTENDANCE_FALLING"
    assert rep["insight"]["talking_point"].startswith("Improve attendance first")
    assert "test attendance 50%" in rep["insight"]["why"]
    att = rep["attendance"]
    assert (att["basis"], att["tests_attended"], att["tests_conducted"]) == ("test", 2, 4)
    assert [m["name"] for m in att["missed"]] == ["Test 3", "Test 4"]
    assert any("No class attendance" in m for m in rep["messages"])
    assert rep["standing"]["rank"] == 6 and rep["standing"]["of"] == 6
    assert [t["name"] for t in rep["standing"]["top3"]] == ["Diya", "Aarav", "Bhavna"]
    assert rep["tests"][2]["attended"] is False and rep["tests"][2]["pct"] is None
    assert rep["mode_note"] == "AB tests excluded from average."
    assert [e["name"] for e in rep["excluded_tests"]] == ["FPT void"]


async def test_class_attendance_basis_and_correlation_sentence(db_session, seed_data):
    ids, _, _ = await _seed(db_session, seed_data)
    await _farhan_class_attendance(db_session, ids["Farhan"])
    [s] = await _gen(db_session, seed_data, ids, "Farhan")
    rep = (await ptm.get(db_session, ADMIN, BRANCH, s["id"]))["report"]
    k = rep["attendance"]["class"]
    assert (k["present"], k["absent"], k["pct"]) == (16, 4, 80.0)
    assert rep["attendance"]["basis"] == "class"
    assert rep["insight"]["color"] == "green" and rep["insight"]["status"] == "Improving"
    assert rep["attendance_vs_marks"]["sentence"].startswith("In weeks with full attendance, average marks were")
    assert [p["week_class_attendance_pct"] for p in rep["attendance_vs_marks"]["points"]] == [100.0, 60.0, 100.0, 60.0]


async def test_all_tests_missed_and_new_student_messages(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    for m in (await db_session.execute(select(StudentMark).where(StudentMark.student_id == ids["Esha"]))).scalars():
        m.is_absent, m.marks_obtained = True, 0
    await db_session.commit()
    [s] = await _gen(db_session, seed_data, ids, "Esha")
    rep = (await ptm.get(db_session, ADMIN, BRANCH, s["id"]))["report"]
    assert rep["insight"]["color"] == "grey"
    assert any("No marks to show" in m for m in rep["messages"])
    assert rep["standing"]["status"] == "UNRANKED"


async def test_parent_view_is_redacted_on_the_server(db_session, seed_data):
    ids, _, _ = await _seed(db_session, seed_data)
    [s] = await _gen(db_session, seed_data, ids, "Chirag")
    await ptm.update(db_session, ADMIN, BRANCH, s["id"], {"notes": "Father worried about travel time.",
                                                         "talking_point": "Let's plan the bus timing together."})
    parent = await ptm.get(db_session, ADMIN, BRANCH, s["id"], "parent")
    rep = parent["report"]
    assert "edits" not in parent and "can_share" not in parent
    assert rep["standing"]["top3"] == [{"rank": 1, "pct": 91.0}, {"rank": 2, "pct": 83.75}, {"rank": 3, "pct": 75.0}]
    assert rep["insight"] == {"status": "Declining", "suggestion": "Let's plan the bus timing together."}
    assert rep["notes"] is None
    blob = str(rep)
    for leak in ("Diya", "Aarav", "red", "LOW_ATTENDANCE", "travel time", "attendance_low"):
        assert leak not in blob, leak
    # teacher opts out of sharing the suggestion; opts in to notes in the PDF
    await ptm.update(db_session, ADMIN, BRANCH, s["id"], {"include_talking_point_in_pdf": False,
                                                         "include_notes_in_pdf": True})
    row = await ptm._row(db_session, ADMIN, BRANCH, s["id"])
    pv = ptm.parent_view(row.snapshot, row, for_pdf=True)
    assert pv["insight"]["suggestion"] is None and pv["notes"] == "Father worried about travel time."
    assert ptm.parent_view(row.snapshot, row)["notes"] is None  # never on screen


async def test_outdated_regenerate_keeps_teacher_edits(db_session, seed_data):
    ids, tests, _ = await _seed(db_session, seed_data)
    [s] = await _gen(db_session, seed_data, ids, "Chirag")
    await ptm.update(db_session, ADMIN, BRANCH, s["id"], {"notes": "Keep me", "discussed": True})
    m = (await db_session.execute(select(StudentMark).where(
        StudentMark.student_id == ids["Chirag"], StudentMark.test_id == tests[2].id))).scalar_one()
    m.is_absent, m.marks_obtained = False, 80.0
    await db_session.commit()
    got = await ptm.get(db_session, ADMIN, BRANCH, s["id"])
    assert got["status"]["outdated"] is True and got["status"]["changed_tests"] == [str(tests[2].id)]
    assert got["report"]["attendance"]["tests_attended"] == 2  # frozen snapshot
    fresh = await ptm.regenerate(db_session, ADMIN, BRANCH, s["id"])
    await db_session.commit()
    assert fresh["status"]["outdated"] is False
    assert fresh["report"]["attendance"]["tests_attended"] == 3
    assert fresh["edits"]["notes"] == "Keep me" and fresh["state"] == "DISCUSSED"


async def test_share_inbox_and_teacher_scope(db_session, seed_data):
    ids, _, _ = await _seed(db_session, seed_data)
    bid = seed_data["batch"].id
    teacher_uid = seed_data["teacher_user"].id
    teacher = pol.PerfScope(False, frozenset({bid}), teacher_uid)
    outsider = pol.PerfScope(False, frozenset({seed_data["batch_b"].id}), uuid.uuid4())
    [s] = await _gen(db_session, seed_data, ids, "Bhavna")

    with pytest.raises(HTTPException) as e:   # teacher not yet assigned -> not a share target
        await ptm.share(db_session, ADMIN, BRANCH, s["id"], teacher_uid)
    assert e.value.status_code == 422
    db_session.add(TeacherBatchMapping(teacher_id=seed_data["teacher"].id, batch_id=bid, branch_id=BRANCH))
    await db_session.commit()
    assert [t["user_id"] for t in await ptm.share_targets(db_session, ADMIN, BRANCH, s["id"])] == [teacher_uid]
    shared = await ptm.share(db_session, ADMIN, BRANCH, s["id"], teacher_uid)
    await db_session.commit()
    assert shared["state"] == "SHARED" and shared["shared_with"] == teacher_uid

    inbox = await ptm.list_reports(db_session, teacher, BRANCH, inbox=True)
    assert [r["id"] for r in inbox] == [s["id"]]
    with pytest.raises(HTTPException) as e:
        await ptm.share(db_session, teacher, BRANCH, s["id"], teacher_uid)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        await ptm.get(db_session, outsider, BRANCH, s["id"])
    assert e.value.status_code == 403
    assert await ptm.list_reports(db_session, outsider, BRANCH) == []
    with pytest.raises(HTTPException) as e:
        await ptm.generate(db_session, outsider, BRANCH, bid, None, FROM, TO)
    assert e.value.status_code == 403
    # teachers may delete only their own reports
    with pytest.raises(HTTPException) as e:
        await ptm.delete(db_session, teacher, BRANCH, s["id"])
    assert e.value.status_code == 403
    [mine] = await _gen(db_session, seed_data, ids, "Diya", scope=teacher)
    await ptm.delete(db_session, teacher, BRANCH, mine["id"])


async def test_batch_summary_prioritises_flags(db_session, seed_data):
    ids, _, _ = await _seed(db_session, seed_data)
    await _gen(db_session, seed_data, ids, "Chirag")
    out = await ptm.batch_summary(db_session, ADMIN, BRANCH, seed_data["batch"].id, FROM, TO)
    colors = [r["color"] for r in out["students"]]
    assert colors == sorted(colors, key=lambda c: ptm.FLAG_ORDER[c])
    assert out["students"][0]["name"] == "Chirag" and out["students"][0]["latest_report"]["state"] == "GENERATED"
    assert sum(out["counts"].values()) == 6 and out["tests"] == 4
    whole = await _gen(db_session, seed_data, ids)
    assert len(whole) == 6


async def test_period_rules(db_session, seed_data):
    a, b = await ptm.period(db_session, BRANCH, "2m", None, None)
    assert 60 <= (b - a).days <= 61
    with pytest.raises(HTTPException):
        await ptm.period(db_session, BRANCH, None, TO, FROM)
    with pytest.raises(HTTPException):
        await ptm.period(db_session, BRANCH, None, FROM - timedelta(days=400), TO)


async def test_pdf_built_from_parent_view(db_session, seed_data, monkeypatch):
    ids, _, _ = await _seed(db_session, seed_data)
    gen = await _gen(db_session, seed_data, ids, "Chirag", "Bhavna")
    rows = await ptm.rows_for_pdf(db_session, ADMIN, BRANCH, [g["id"] for g in gen])
    reps = [(ptm.parent_view(r.snapshot, r, for_pdf=True), ptm.report_code(r.id), r.generated_at.isoformat())
            for r in rows]
    doc = ptm_export.html_doc(reps, brand="Matrix", cover={"batch": "CET B1", "from": "2026-11-01",
                                                          "to": "2026-11-30", "mode_label": "Absent Mode: B"})
    assert doc.count("class='page'") == 2 and "class='page cover'" in doc
    assert "Absent Mode: B" in doc and "class='ab'>AB<" in doc and "Data as of" in doc
    assert "Where your child stands" in doc and "What we suggest next" in doc
    for leak in ("Diya", "Aarav", "LOW_ATTENDANCE"):
        assert leak not in doc
    captured = {}

    async def fake(html_doc, landscape=False, footer_html=None):
        captured["footer"] = footer_html
        return b"%PDF-1.4"

    monkeypatch.setattr(ptm_export, "render_html_to_pdf", fake)
    assert (await ptm_export.pdf(reps, brand="Matrix")).startswith(b"%PDF")
    assert "pageNumber" in captured["footer"]


async def test_api_flow(db_session, seed_data, client, monkeypatch):
    ids, _, _ = await _seed(db_session, seed_data)
    cookie = _cookie(seed_data["admin_user"].id, ["super_admin"])
    p = {"branch_id": str(BRANCH)}
    bid = str(seed_data["batch"].id)
    r = await client.get(f"/api/v1/performance/ptm/batches/{bid}/summary",
                         params={**p, "date_from": str(FROM), "date_to": str(TO)}, cookies=cookie)
    assert r.status_code == 200, r.text
    r = await client.post("/api/v1/performance/ptm", params=p, cookies=cookie,
                          json={"batch_id": bid, "student_ids": [str(ids["Chirag"])],
                                "date_from": str(FROM), "date_to": str(TO)})
    assert r.status_code == 200, r.text
    rid = r.json()[0]["id"]
    r = await client.get(f"/api/v1/performance/ptm/{rid}", params={**p, "view": "parent"}, cookies=cookie)
    assert r.status_code == 200 and "Diya" not in r.text
    r = await client.patch(f"/api/v1/performance/ptm/{rid}", params=p, cookies=cookie,
                           json={"outcome": "Agreed on daily attendance", "discussed": True})
    assert r.json()["state"] == "DISCUSSED"

    async def fake(html_doc, landscape=False, footer_html=None):
        return b"%PDF-1.4"

    monkeypatch.setattr(ptm_export, "render_html_to_pdf", fake)
    r = await client.get(f"/api/v1/performance/ptm/{rid}/pdf", params=p, cookies=cookie)
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('Chirag_PTM.pdf"')
    r = await client.get("/api/v1/performance/ptm", params=p, cookies=cookie)
    assert len(r.json()) == 1
