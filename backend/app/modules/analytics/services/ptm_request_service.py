"""PTM report requests (PRD 5.3 / Phase 2 "request/approval workflow with
notifications").

Only used when the academy switches on request approval; otherwise teachers
generate reports for their batches directly. Flow:

    teacher requests  ->  admins notified  ->  admin approves / rejects
    approve: reports are generated and shared with the teacher (in their
             inbox, notified). A batch-sized request runs as a background job.
    reject:  the teacher is notified with the admin's note.
    cancel:  the teacher withdraws a request that is still pending.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.models.analytics_models import PtmRequest
from app.modules.analytics.repositories import performance_repository as repo
from app.modules.analytics.services import perf_job_service as jobs
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.analytics.services import ptm_service as ptm
from app.modules.audit.services import audit_service
from app.modules.teacher_portal.services.workflow_common import notify

STATES = ("REQUESTED", "APPROVED", "REJECTED", "CANCELLED")


async def _names(session: AsyncSession, branch_id: uuid.UUID, rows: list[PtmRequest]) -> tuple[dict, dict, dict]:
    users = await repo.user_names(session, [u for r in rows for u in (r.requested_by, r.decided_by)])
    batch_names = dict(await repo.batches(session, branch_id, list({r.batch_id for r in rows}))) if rows else {}
    sids = {uuid.UUID(s) for r in rows for s in (r.student_ids or [])}
    students = {}
    if sids:
        members = await repo.batch_members(session, branch_id, list({r.batch_id for r in rows}))
        students = {m.id: m.name for lst in members.values() for m in lst if m.id in sids}
    return users, batch_names, students


def _view(r: PtmRequest, users: dict, batch_names: dict, students: dict, *, me: uuid.UUID | None) -> dict:
    sids = [uuid.UUID(s) for s in r.student_ids or []]
    return {
        "id": r.id, "state": r.state, "batch_id": r.batch_id, "batch_name": batch_names.get(r.batch_id, "—"),
        "student_ids": sids, "student_names": [students.get(s, "—") for s in sids],
        "whole_batch": not sids,
        "period": {"from": r.period_from, "to": r.period_to},
        "reason": r.reason, "requested_by": r.requested_by, "requested_by_name": users.get(r.requested_by, "—"),
        "requested_at": r.created_at, "decided_by_name": users.get(r.decided_by) if r.decided_by else None,
        "decided_at": r.decided_at, "decision_note": r.decision_note,
        "report_ids": r.report_ids or [], "job_id": r.job_id, "mine": r.requested_by == me,
    }


async def _one(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, request_id: uuid.UUID) -> PtmRequest:
    r = await repo.ptm_request(session, branch_id, request_id)
    if r is None or (not scope.is_admin and r.requested_by != scope.user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    return r


async def view_one(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, r: PtmRequest) -> dict:
    users, batch_names, students = await _names(session, branch_id, [r])
    return _view(r, users, batch_names, students, me=scope.user_id)


async def create(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, batch_id: uuid.UUID,
    student_ids: list[uuid.UUID] | None, start: date, end: date, reason: str | None,
) -> dict:
    if scope.is_admin:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Admins generate reports directly")
    if not (await pol.resolve(session, branch_id)).ptm_request_approval:
        raise HTTPException(status.HTTP_409_CONFLICT, "Request approval is off — generate the report directly")
    scope.require_batch(batch_id)
    batch = await repo.batches(session, branch_id, [batch_id])
    if not batch:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found")
    members = {m.id: m for m in (await repo.batch_members(session, branch_id, [batch_id])).get(batch_id, [])}
    ids = list(dict.fromkeys(student_ids or []))
    if any(s not in members for s in ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Every student must be a current member of this batch")
    key = sorted(str(s) for s in ids)
    for open_req in await repo.ptm_requests(session, branch_id, requested_by=scope.user_id, state="REQUESTED"):
        if (open_req.batch_id == batch_id and sorted(open_req.student_ids or []) == key
                and open_req.period_from == start and open_req.period_to == end):
            raise HTTPException(status.HTTP_409_CONFLICT, "You already have this request pending")
    r = PtmRequest(
        branch_id=branch_id, batch_id=batch_id, student_ids=[str(s) for s in ids],
        period_from=start, period_to=end, requested_by=scope.user_id,
        reason=(reason or "").strip()[:1000] or None, state="REQUESTED", report_ids=[],
        created_by=scope.user_id, updated_by=scope.user_id,
    )
    session.add(r)
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="CREATE", table_name="ptm_requests", record_id=r.id,
        new_values={"batch_id": str(batch_id), "students": len(ids) or "all"}, branch_id=branch_id,
    )
    who = (await repo.user_names(session, [scope.user_id])).get(scope.user_id, "A teacher")
    what = (members[ids[0]].name if len(ids) == 1 else f"{len(ids)} students" if ids else "the whole batch")
    for admin in await repo.admin_user_ids(session, branch_id, pol.ADMIN_ROLES):
        await notify(session, branch_id=branch_id, user_id=admin, record_type="ptm_request", record_id=r.id,
                     message=f"{who} requested PTM reports: {what}, {batch[0][1]}", actor_user_id=scope.user_id)
    return await view_one(session, scope, branch_id, r)


async def list_requests(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
                        state: str | None = None) -> list[dict]:
    if state is not None and state not in STATES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown state")
    rows = await repo.ptm_requests(session, branch_id, requested_by=None if scope.is_admin else scope.user_id,
                                   state=state)
    users, batch_names, students = await _names(session, branch_id, rows)
    return [_view(r, users, batch_names, students, me=scope.user_id) for r in rows]


def _require_pending(r: PtmRequest) -> None:
    if r.state != "REQUESTED":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request is already {r.state.lower()}")


async def approve(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
                  request_id: uuid.UUID, note: str | None) -> dict:
    scope.require_admin()
    r = await _one(session, scope, branch_id, request_id)
    _require_pending(r)
    if r.requested_by not in {u for u, _ in await repo.batch_teacher_users(session, r.batch_id)}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "That teacher is no longer assigned to this batch — reject the request instead")
    now = datetime.now(timezone.utc)
    r.state, r.decided_by, r.decided_at = "APPROVED", scope.user_id, now
    r.decision_note = (note or "").strip()[:1000] or None
    r.updated_by = scope.user_id
    ids = [uuid.UUID(s) for s in r.student_ids or []]
    n = len(ids) or len((await repo.batch_members(session, branch_id, [r.batch_id])).get(r.batch_id, []))
    await audit_service.log_action(
        session, user_id=scope.user_id, action="UPDATE", table_name="ptm_requests", record_id=r.id,
        new_values={"state": "APPROVED", "students": n}, branch_id=branch_id,
    )
    if n >= jobs.BACKGROUND_FROM:
        await session.flush()
        job = await jobs.create_ptm_job(
            session, scope, branch_id, r.batch_id, ids or None, r.period_from, r.period_to,
            share_with=r.requested_by, request_id=r.id, enforce_approval=False,
        )
        r.job_id = uuid.UUID(str(job["id"]))
        await notify(session, branch_id=branch_id, user_id=r.requested_by, record_type="ptm_request",
                     record_id=r.id, actor_user_id=scope.user_id,
                     message=f"Your PTM request was approved — {n} reports are being prepared; you'll be notified")
    else:
        summaries = await ptm.generate(session, scope, branch_id, r.batch_id, ids or None,
                                       r.period_from, r.period_to, enforce_approval=False,
                                       share_with=r.requested_by)
        r.report_ids = [str(s["id"]) for s in summaries]
    await session.flush()
    return await view_one(session, scope, branch_id, r)


async def reject(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
                 request_id: uuid.UUID, note: str | None) -> dict:
    scope.require_admin()
    r = await _one(session, scope, branch_id, request_id)
    _require_pending(r)
    note = (note or "").strip()
    if len(note) < 3:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Tell the teacher why (3+ characters)")
    r.state, r.decided_by, r.decided_at, r.decision_note = "REJECTED", scope.user_id, datetime.now(timezone.utc), note[:1000]
    r.updated_by = scope.user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="UPDATE", table_name="ptm_requests", record_id=r.id,
        new_values={"state": "REJECTED"}, branch_id=branch_id,
    )
    await notify(session, branch_id=branch_id, user_id=r.requested_by, record_type="ptm_request", record_id=r.id,
                 actor_user_id=scope.user_id, message=f"Your PTM request was declined: {note[:300]}")
    return await view_one(session, scope, branch_id, r)


async def cancel(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, request_id: uuid.UUID) -> dict:
    r = await _one(session, scope, branch_id, request_id)
    if r.requested_by != scope.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the teacher who asked can withdraw a request")
    _require_pending(r)
    r.state, r.updated_by = "CANCELLED", scope.user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="UPDATE", table_name="ptm_requests", record_id=r.id,
        new_values={"state": "CANCELLED"}, branch_id=branch_id,
    )
    return await view_one(session, scope, branch_id, r)
