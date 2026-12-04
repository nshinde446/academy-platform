"""Background jobs for the Performance suite (PRD 5.7: "Batch report of 100+
students: generated as a background job with progress and download link").

A job row is created and committed by the API, then a Celery worker runs it:
generate the PTM reports (progress every 10), render one PDF with a cover page,
write it to storage, notify the requester. The file expires after
``JOB_TTL_DAYS``; the hourly housekeeping sweep deletes it and fails jobs that
got stuck (worker restarted mid-run, broker down).

The worker re-creates the requester's access scope from what was snapshotted
at request time, so a job can never reach batches the requester couldn't.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage.backend import get_storage_backend
from app.modules.analytics.models.analytics_models import PerfJob
from app.modules.analytics.repositories import performance_repository as repo
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.analytics.services import ptm_service as ptm
from app.modules.audit.services import audit_service
from app.modules.teacher_portal.services.workflow_common import notify

logger = logging.getLogger(__name__)

KIND_PTM_BATCH = "PTM_BATCH"
JOB_TTL_DAYS = 7
STUCK_RUNNING = timedelta(minutes=45)
STUCK_QUEUED = timedelta(hours=2)
# Below this many students the UI prints synchronously; at or above it the
# work goes to the worker (a 100+ page Chromium render can outlive the ~30 s
# HTTP gateway timeout).
BACKGROUND_FROM = 30


def enqueue(job_id: uuid.UUID) -> None:
    """Hand the job to Celery. Tests replace this; a broker outage leaves the
    job QUEUED and housekeeping fails it after ``STUCK_QUEUED``."""
    from app.core.jobs.celery_app import celery_app

    try:
        celery_app.send_task("performance.run_job", args=[str(job_id)])
    except Exception:  # pragma: no cover - broker down
        logger.exception("could not enqueue performance job %s", job_id)


def view(job: PerfJob) -> dict:
    p = job.params or {}
    return {
        "id": job.id, "kind": job.kind, "state": job.state, "phase": job.phase,
        "total": job.total, "done": job.done,
        "percent": (round(job.done / job.total * 100) if job.total else (100 if job.state == "DONE" else 0)),
        "batch_id": p.get("batch_id"), "batch_name": p.get("batch_name"), "students": p.get("students"),
        "period": {"from": p.get("from"), "to": p.get("to")},
        "file_name": job.file_name, "downloadable": job.state == "DONE" and bool(job.storage_key),
        "error": job.error, "result": job.result,
        "created_at": job.created_at, "started_at": job.started_at, "finished_at": job.finished_at,
        "expires_at": (job.finished_at + timedelta(days=JOB_TTL_DAYS)) if job.finished_at and job.state == "DONE" else None,
    }


async def create_ptm_job(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, batch_id: uuid.UUID,
    student_ids: list[uuid.UUID] | None, start: date, end: date, *, cover: bool = True,
    share_with: uuid.UUID | None = None, request_id: uuid.UUID | None = None, enforce_approval: bool = True,
) -> dict:
    scope.require_batch(batch_id)
    if enforce_approval:
        await ptm.require_generate_allowed(session, scope, branch_id)
    batch = await repo.batches(session, branch_id, [batch_id])
    if not batch:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found")
    members = (await repo.batch_members(session, branch_id, [batch_id])).get(batch_id, [])
    ids = list(dict.fromkeys(student_ids or []))
    member_ids = {m.id for m in members}
    if ids and any(s not in member_ids for s in ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Every student must be a current member of this batch")
    n = len(ids) if ids else len(members)
    if n == 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This batch has no students")
    if n > ptm.MAX_BATCH_GENERATE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"At most {ptm.MAX_BATCH_GENERATE} reports per job")
    job = PerfJob(
        branch_id=branch_id, kind=KIND_PTM_BATCH, state="QUEUED", phase="Waiting to start", total=n + 1, done=0,
        params={
            "batch_id": str(batch_id), "batch_name": batch[0][1], "student_ids": [str(s) for s in ids],
            "students": n, "from": start.isoformat(), "to": end.isoformat(), "cover": cover,
            "share_with": str(share_with) if share_with else None,
            "request_id": str(request_id) if request_id else None,
            # requester's authority at request time — the worker never widens it
            "actor": str(scope.user_id), "scope_admin": scope.is_admin,
            "scope_batches": None if scope.batch_ids is None else sorted(str(b) for b in scope.batch_ids),
        },
        created_by=scope.user_id, updated_by=scope.user_id,
    )
    session.add(job)
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="CREATE", table_name="perf_jobs", record_id=job.id,
        new_values={"kind": job.kind, "batch_id": str(batch_id), "students": n}, branch_id=branch_id,
    )
    await session.commit()  # the worker must be able to see the row
    enqueue(job.id)
    return view(job)


async def _job_for(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, job_id: uuid.UUID) -> PerfJob:
    job = await repo.perf_job(session, job_id, branch_id)
    if job is None or (not scope.is_admin and job.created_by != scope.user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job


async def get(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, job_id: uuid.UUID) -> dict:
    return view(await _job_for(session, scope, branch_id, job_id))


async def list_jobs(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID) -> list[dict]:
    rows = await repo.perf_jobs(session, branch_id, created_by=None if scope.is_admin else scope.user_id)
    return [view(j) for j in rows]


async def download(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
                   job_id: uuid.UUID) -> tuple[bytes, str]:
    job = await _job_for(session, scope, branch_id, job_id)
    if job.state == "EXPIRED":
        raise HTTPException(status.HTTP_410_GONE, "This file has expired — run the job again")
    if job.state != "DONE" or not job.storage_key:
        raise HTTPException(status.HTTP_409_CONFLICT, "The file isn't ready yet")
    return get_storage_backend().read(job.storage_key), job.file_name or "PTM.pdf"


# ── worker side ─────────────────────────────────────────────────────────────


def _scope_from(p: dict) -> pol.PerfScope:
    batches = p.get("scope_batches")
    return pol.PerfScope(bool(p.get("scope_admin")),
                         None if batches is None else frozenset(uuid.UUID(b) for b in batches),
                         uuid.UUID(p["actor"]))


async def run(session: AsyncSession, job_id: uuid.UUID) -> str:
    """Execute one job. Idempotent: only a QUEUED job is picked up."""
    job = await repo.perf_job(session, job_id)
    if job is None:
        return "missing"
    if job.state != "QUEUED":
        return job.state
    job.state, job.started_at, job.phase = "RUNNING", datetime.now(timezone.utc), "Generating reports"
    await session.commit()
    p = dict(job.params or {})
    try:
        scope = _scope_from(p)
        batch_id = uuid.UUID(p["batch_id"])
        share_with = uuid.UUID(p["share_with"]) if p.get("share_with") else None

        async def progress(done: int, total: int) -> None:
            job.done, job.total = done, total + 1  # +1 = the PDF render step
            job.phase = f"Generating reports ({done}/{total})"
            await session.commit()

        summaries = await ptm.generate(
            session, scope, job.branch_id, batch_id, [uuid.UUID(s) for s in p.get("student_ids") or []] or None,
            date.fromisoformat(p["from"]), date.fromisoformat(p["to"]),
            enforce_approval=False, share_with=share_with, progress=progress,
        )
        report_ids = [s["id"] for s in summaries]
        job.phase = "Building the PDF"
        await session.commit()
        rows = await ptm.rows_for_pdf(session, scope, job.branch_id, report_ids)
        data, name = await ptm.pdf_bytes(rows, cover=bool(p.get("cover", True)))
        key = f"performance/jobs/{job.id}.pdf"
        get_storage_backend().write(key, data)
        job.storage_key, job.file_name = key, name
        job.done = job.total
        job.state, job.phase, job.finished_at = "DONE", "Ready", datetime.now(timezone.utc)
        job.result = {"report_ids": [str(r) for r in report_ids], "count": len(report_ids), "bytes": len(data)}
        if p.get("request_id"):
            req = await repo.ptm_request(session, job.branch_id, uuid.UUID(p["request_id"]))
            if req is not None:
                req.report_ids = [str(r) for r in report_ids]
        await notify(
            session, branch_id=job.branch_id, user_id=job.created_by, record_type="perf_job", record_id=job.id,
            message=f"PTM PDF for {p.get('batch_name', 'the batch')} ({len(report_ids)} reports) is ready to download",
        )
        await session.commit()
        return "DONE"
    except Exception as exc:  # noqa: BLE001 - recorded on the job, surfaced to the user
        logger.exception("performance job %s failed", job_id)
        await session.rollback()
        job = await repo.perf_job(session, job_id)
        if job is not None:
            detail = exc.detail if isinstance(exc, HTTPException) else "Unexpected error — try again"
            job.state, job.phase, job.error = "FAILED", "Failed", str(detail)[:500]
            job.finished_at = datetime.now(timezone.utc)
            await notify(
                session, branch_id=job.branch_id, user_id=job.created_by, record_type="perf_job", record_id=job.id,
                message=f"PTM PDF for {p.get('batch_name', 'the batch')} failed: {str(detail)[:200]}",
            )
            await session.commit()
        return "FAILED"


async def housekeeping(session: AsyncSession, now: datetime | None = None) -> dict:
    """Fail stuck jobs and delete expired files. Safe to run repeatedly."""
    now = now or datetime.now(timezone.utc)
    stuck = expired = 0
    for job in await repo.perf_jobs_in_state(session, ("QUEUED", "RUNNING", "DONE")):
        created = _aware(job.created_at)
        if job.state == "RUNNING" and job.started_at and now - _aware(job.started_at) > STUCK_RUNNING:
            job.state, job.phase, job.error, job.finished_at = "FAILED", "Failed", "Timed out — try again", now
            stuck += 1
        elif job.state == "QUEUED" and created and now - created > STUCK_QUEUED:
            job.state, job.phase, job.error, job.finished_at = (
                "FAILED", "Failed", "The background worker didn't pick this up — try again", now)
            stuck += 1
        elif job.state == "DONE" and job.finished_at and now - _aware(job.finished_at) > timedelta(days=JOB_TTL_DAYS):
            if job.storage_key:
                try:
                    get_storage_backend().delete(job.storage_key)
                except Exception:  # noqa: BLE001 - already gone is fine
                    logger.warning("could not delete %s", job.storage_key)
            job.storage_key, job.state, job.phase = None, "EXPIRED", "Expired"
            expired += 1
    await session.flush()
    return {"stuck": stuck, "expired": expired}


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
