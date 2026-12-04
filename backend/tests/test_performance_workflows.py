"""Performance suite slice 5 — PTM request/approval, background PDF jobs,
MATRIX month-end reminders + auto-close + progress series."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.storage.backend import StorageBackend, reset_storage_backend_for_tests
from app.modules.analytics.models.analytics_models import PerfJob
from app.modules.analytics.services import matrix_service as mx
from app.modules.analytics.services import perf_job_service as jobs
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.analytics.services import ptm_export
from app.modules.analytics.services import ptm_request_service as req
from app.modules.analytics.services import ptm_service as ptm
from app.modules.teacher.models.teacher_models import TeacherBatchMapping
from app.modules.teacher_portal.models.workflow_models import PortalNotification
from tests.test_performance_analytics import ADMIN, BRANCH, FROM, TO, _cookie, _seed

NOV = date(2026, 11, 1)


class MemoryStorage(StorageBackend):
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def write(self, storage_key, data):
        self.files[storage_key] = data

    def read(self, storage_key):
        return self.files[storage_key]

    def delete(self, storage_key):
        self.files.pop(storage_key, None)

    def exists(self, storage_key):
        return storage_key in self.files

    def size(self, storage_key):
        return len(self.files[storage_key])


@pytest.fixture
def storage():
    mem = MemoryStorage()
    reset_storage_backend_for_tests(mem)
    yield mem
    reset_storage_backend_for_tests(None)


@pytest.fixture
def queued(monkeypatch):
    """Capture enqueued job ids instead of talking to Celery; fake the PDF render."""
    ids: list[uuid.UUID] = []
    monkeypatch.setattr(jobs, "enqueue", lambda job_id: ids.append(job_id))

    async def fake_pdf(reports, brand, cover=None):
        return b"%PDF-1.4 " + str(len(reports)).encode() + (b" cover" if cover else b"")

    monkeypatch.setattr(ptm_export, "pdf", fake_pdf)
    return ids


async def _notes(db, user_id, record_type=None):
    q = select(PortalNotification).where(PortalNotification.user_id == user_id)
    if record_type:
        q = q.where(PortalNotification.record_type == record_type)
    return list((await db.execute(q.order_by(PortalNotification.created_at))).scalars().all())


async def _setup(db, seed_data, *, approval: bool):
    ids, tests, _ = await _seed(db, seed_data)
    bid = seed_data["batch"].id
    db.add(TeacherBatchMapping(teacher_id=seed_data["teacher"].id, batch_id=bid, branch_id=BRANCH))
    if approval:
        await pol.save_policy(db, BRANCH, None, {"ptm_request_approval": True}, ADMIN.user_id)
    await db.commit()
    teacher = pol.PerfScope(False, frozenset({bid}), seed_data["teacher_user"].id)
    return ids, bid, teacher


# ── settings ────────────────────────────────────────────────────────────────


async def test_workflow_options_are_academy_wide_and_validated(db_session, seed_data):
    await _seed(db_session, seed_data)
    eff = await pol.resolve(db_session, BRANCH)
    assert (eff.ptm_request_approval, eff.matrix_auto_close_days) == (False, 3)   # defaults
    with pytest.raises(HTTPException) as e:
        await pol.save_policy(db_session, BRANCH, seed_data["batch"].id, {"ptm_request_approval": True}, ADMIN.user_id)
    assert e.value.status_code == 422 and "academy-wide" in e.value.detail
    with pytest.raises(HTTPException):
        await pol.save_policy(db_session, BRANCH, None, {"matrix_auto_close_days": 40}, ADMIN.user_id)
    await pol.save_policy(db_session, BRANCH, None, {"ptm_request_approval": True, "matrix_auto_close_days": 0},
                          ADMIN.user_id)
    await db_session.commit()
    eff = await pol.resolve(db_session, BRANCH, seed_data["batch"].id)
    assert (eff.ptm_request_approval, eff.matrix_auto_close_days) == (True, 0)
    assert (await pol.settings_view(db_session, BRANCH))["global"]["ptm_request_approval"] is True


# ── PTM requests ────────────────────────────────────────────────────────────


async def test_approval_off_teacher_generates_and_cannot_request(db_session, seed_data):
    ids, bid, teacher = await _setup(db_session, seed_data, approval=False)
    out = await ptm.generate(db_session, teacher, BRANCH, bid, [ids["Diya"]], FROM, TO)
    assert len(out) == 1
    with pytest.raises(HTTPException) as e:
        await req.create(db_session, teacher, BRANCH, bid, [ids["Diya"]], FROM, TO, None)
    assert e.value.status_code == 409


async def test_request_approve_shares_reports_and_notifies(db_session, seed_data):
    ids, bid, teacher = await _setup(db_session, seed_data, approval=True)
    with pytest.raises(HTTPException) as e:   # direct generation now needs approval
        await ptm.generate(db_session, teacher, BRANCH, bid, [ids["Diya"]], FROM, TO)
    assert e.value.status_code == 403 and "send a request" in e.value.detail

    r = await req.create(db_session, teacher, BRANCH, bid, [ids["Diya"], ids["Chirag"]], FROM, TO, "PTM on Saturday")
    await db_session.commit()
    assert r["state"] == "REQUESTED" and r["student_names"] == ["Diya", "Chirag"] and r["mine"] is True
    [n] = await _notes(db_session, ADMIN.user_id, "ptm_request")
    assert "requested PTM reports: 2 students" in n.message and n.record_id == r["id"]
    with pytest.raises(HTTPException) as e:
        await req.create(db_session, teacher, BRANCH, bid, [ids["Chirag"], ids["Diya"]], FROM, TO, None)
    assert e.value.status_code == 409   # same request already pending

    assert [x["id"] for x in await req.list_requests(db_session, ADMIN, BRANCH, "REQUESTED")] == [r["id"]]
    with pytest.raises(HTTPException):
        await req.approve(db_session, teacher, BRANCH, r["id"], None)   # admins only

    done = await req.approve(db_session, ADMIN, BRANCH, r["id"], "Approved for Saturday")
    await db_session.commit()
    assert done["state"] == "APPROVED" and len(done["report_ids"]) == 2 and done["job_id"] is None
    inbox = await ptm.list_reports(db_session, teacher, BRANCH, inbox=True)
    assert sorted(x["id"] for x in inbox) == sorted(uuid.UUID(i) for i in done["report_ids"])
    assert all(x["state"] == "SHARED" for x in inbox)
    [ready] = await _notes(db_session, teacher.user_id, "ptm_reports")
    assert "2 PTM reports" in ready.message
    with pytest.raises(HTTPException) as e:
        await req.approve(db_session, ADMIN, BRANCH, r["id"], None)
    assert e.value.status_code == 409


async def test_reject_needs_a_reason_and_cancel_is_owner_only(db_session, seed_data):
    ids, bid, teacher = await _setup(db_session, seed_data, approval=True)
    r1 = await req.create(db_session, teacher, BRANCH, bid, None, FROM, TO, None)
    r2 = await req.create(db_session, teacher, BRANCH, bid, [ids["Esha"]], FROM, TO, None)
    await db_session.commit()
    assert r1["whole_batch"] is True
    with pytest.raises(HTTPException):
        await req.reject(db_session, ADMIN, BRANCH, r1["id"], "")
    out = await req.reject(db_session, ADMIN, BRANCH, r1["id"], "Batch PTM is next month")
    assert out["state"] == "REJECTED"
    assert any("declined: Batch PTM is next month" in n.message for n in await _notes(db_session, teacher.user_id))
    with pytest.raises(HTTPException) as e:
        await req.cancel(db_session, ADMIN, BRANCH, r2["id"])
    assert e.value.status_code == 403
    assert (await req.cancel(db_session, teacher, BRANCH, r2["id"]))["state"] == "CANCELLED"
    outsider = pol.PerfScope(False, frozenset({bid}), uuid.uuid4())
    assert await req.list_requests(db_session, outsider, BRANCH) == []


# ── background jobs ─────────────────────────────────────────────────────────


async def test_big_approval_runs_as_background_job(db_session, seed_data, storage, queued, monkeypatch):
    ids, bid, teacher = await _setup(db_session, seed_data, approval=True)
    monkeypatch.setattr(jobs, "BACKGROUND_FROM", 3)
    r = await req.create(db_session, teacher, BRANCH, bid, None, FROM, TO, None)
    out = await req.approve(db_session, ADMIN, BRANCH, r["id"], None)
    await db_session.commit()
    assert out["job_id"] is not None and out["report_ids"] == [] and queued == [out["job_id"]]
    assert any("being prepared" in n.message for n in await _notes(db_session, teacher.user_id, "ptm_request"))

    assert await jobs.run(db_session, out["job_id"]) == "DONE"
    assert await jobs.run(db_session, out["job_id"]) == "DONE"   # idempotent
    job = await jobs.get(db_session, ADMIN, BRANCH, out["job_id"])
    assert (job["state"], job["percent"], job["downloadable"], job["result"]["count"]) == ("DONE", 100, True, 6)
    data, name = await jobs.download(db_session, ADMIN, BRANCH, out["job_id"])
    assert data == b"%PDF-1.4 6 cover" and name.endswith("_PTM.pdf")
    request = (await req.list_requests(db_session, ADMIN, BRANCH))[0]
    assert len(request["report_ids"]) == 6
    assert len(await ptm.list_reports(db_session, teacher, BRANCH, inbox=True)) == 6
    assert any("is ready to download" in n.message for n in await _notes(db_session, ADMIN.user_id, "perf_job"))


async def test_job_scope_failure_and_housekeeping(db_session, seed_data, storage, queued):
    ids, bid, teacher = await _setup(db_session, seed_data, approval=False)
    with pytest.raises(HTTPException) as e:   # not this teacher's batch
        await jobs.create_ptm_job(db_session, teacher, BRANCH, seed_data["batch_b"].id, None, FROM, TO)
    assert e.value.status_code == 403
    job = await jobs.create_ptm_job(db_session, teacher, BRANCH, bid, [ids["Diya"], ids["Aarav"]], FROM, TO)
    assert (job["state"], job["students"], job["total"]) == ("QUEUED", 2, 3)
    other = pol.PerfScope(False, frozenset({bid}), uuid.uuid4())
    with pytest.raises(HTTPException) as e:
        await jobs.get(db_session, other, BRANCH, job["id"])
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        await jobs.download(db_session, teacher, BRANCH, job["id"])
    assert e.value.status_code == 409

    assert await jobs.run(db_session, job["id"]) == "DONE"
    row = (await db_session.execute(select(PerfJob).where(PerfJob.id == job["id"]))).scalar_one()
    assert row.storage_key in storage.files

    # a failing job records a readable error and notifies
    bad = await jobs.create_ptm_job(db_session, teacher, BRANCH, bid, [ids["Esha"]], FROM, TO)
    bad_row = (await db_session.execute(select(PerfJob).where(PerfJob.id == bad["id"]))).scalar_one()
    bad_row.params = {**bad_row.params, "scope_batches": []}   # authority gone
    await db_session.commit()
    assert await jobs.run(db_session, bad["id"]) == "FAILED"
    failed = await jobs.get(db_session, teacher, BRANCH, bad["id"])
    assert failed["error"] == "This batch is not assigned to you"

    stuck = await jobs.create_ptm_job(db_session, teacher, BRANCH, bid, [ids["Esha"]], FROM, TO)
    now = datetime.now(timezone.utc)
    out = await jobs.housekeeping(db_session, now + timedelta(hours=3))
    assert out == {"stuck": 1, "expired": 0}
    assert (await jobs.get(db_session, teacher, BRANCH, stuck["id"]))["state"] == "FAILED"
    out = await jobs.housekeeping(db_session, now + timedelta(days=jobs.JOB_TTL_DAYS + 1))
    assert out["expired"] == 1 and row.storage_key is None and storage.files == {}
    with pytest.raises(HTTPException) as e:
        await jobs.download(db_session, teacher, BRANCH, job["id"])
    assert e.value.status_code == 410
    assert [j["id"] for j in await jobs.list_jobs(db_session, other, BRANCH)] == []


async def test_job_api(db_session, seed_data, client, storage, queued):
    ids, bid, _ = await _setup(db_session, seed_data, approval=False)
    cookie = _cookie(seed_data["admin_user"].id, ["super_admin"])
    p = {"branch_id": str(BRANCH)}
    me = (await client.get("/api/v1/performance/me", params=p, cookies=cookie)).json()
    assert me["ptm_request_approval"] is False and me["background_from"] == jobs.BACKGROUND_FROM
    r = await client.post("/api/v1/performance/ptm/jobs", params=p, cookies=cookie,
                          json={"batch_id": str(bid), "date_from": "2026-11-01", "date_to": "2026-11-30"})
    assert r.status_code == 202, r.text
    jid = r.json()["id"]
    assert (await client.get("/api/v1/performance/ptm/requests", params=p, cookies=cookie)).json() == []
    assert (await client.get(f"/api/v1/performance/ptm/jobs/{jid}/download", params=p,
                             cookies=cookie)).status_code == 409
    await jobs.run(db_session, uuid.UUID(jid))
    r = await client.get(f"/api/v1/performance/ptm/jobs/{jid}/download", params=p, cookies=cookie)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert len((await client.get("/api/v1/performance/ptm/jobs", params=p, cookies=cookie)).json()) == 1


# ── MATRIX month end ────────────────────────────────────────────────────────


async def _active_comp(db, seed_data, ids):
    c = await mx.create(db, ADMIN, BRANCH, {"batch_id": seed_data["batch"].id, "month": NOV,
                                            "allow_plus_one": True, "teacher_user_id": seed_data["teacher_user"].id})
    await mx.save_groups(db, ADMIN, BRANCH, c["id"], [
        {"name": "Thunder Tigers", "student_ids": list(ids.values())},
    ])
    out = await mx.lock(db, ADMIN, BRANCH, c["id"])
    await db.commit()
    return out


async def test_progress_series_is_cumulative(db_session, seed_data):
    ids, _, _ = await _setup(db_session, seed_data, approval=False)
    c = await _active_comp(db_session, seed_data, ids)
    [row] = c["leaderboard"]["rows"]
    assert len(row["progress"]) == len(c["leaderboard"]["tests"]) == 4
    assert row["progress"][-1] == row["score"]
    assert c["auto_close_on"] == date(2026, 12, 4)   # Nov 30 + 3 grace days


async def test_month_end_reminder_then_auto_close(db_session, seed_data):
    ids, _, teacher = await _setup(db_session, seed_data, approval=False)
    c = await _active_comp(db_session, seed_data, ids)
    end = date(2026, 11, 30)

    assert await mx.month_end_sweep(db_session, lambda _b: end - timedelta(days=1)) == {"reminded": 0, "closed": 0}
    assert await mx.month_end_sweep(db_session, lambda _b: end) == {"reminded": 1, "closed": 0}
    assert await mx.month_end_sweep(db_session, lambda _b: end + timedelta(days=2)) == {"reminded": 0, "closed": 0}
    [n] = await _notes(db_session, teacher.user_id, "matrix")
    assert "closes automatically on 04 Dec" in n.message

    assert await mx.month_end_sweep(db_session, lambda _b: date(2026, 12, 4)) == {"reminded": 0, "closed": 1}
    await db_session.commit()
    got = await mx.get(db_session, ADMIN, BRANCH, c["id"])
    assert got["state"] == "CLOSED" and got["auto_closed"] is True and got["closed_by_name"] is None
    assert got["winners"][0]["name"] == "Thunder Tigers"
    assert any("closed automatically — winner: Thunder Tigers" in x.message
               for x in await _notes(db_session, teacher.user_id, "matrix"))


async def test_auto_close_off_only_reminds(db_session, seed_data):
    ids, _, teacher = await _setup(db_session, seed_data, approval=False)
    await pol.save_policy(db_session, BRANCH, None, {"matrix_auto_close_days": 0}, ADMIN.user_id)
    c = await _active_comp(db_session, seed_data, ids)
    assert c["auto_close_on"] is None
    assert await mx.month_end_sweep(db_session, lambda _b: date(2027, 1, 15)) == {"reminded": 1, "closed": 0}
    [n] = await _notes(db_session, teacher.user_id, "matrix")
    assert "close it to declare the winner" in n.message
    assert (await mx.get(db_session, ADMIN, BRANCH, c["id"]))["state"] == "ACTIVE"
