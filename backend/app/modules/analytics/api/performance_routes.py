"""Academic Performance suite — /performance/* (docs/academic-performance-suite.md).

HTTP only: every route resolves the caller's batch scope server-side (teachers
see assigned batches only) and delegates to the services.
"""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import get_settings

from app.core.database.session import get_db
from app.modules.analytics.schemas.analytics_schemas import (
    CompiledRankRequest,
    CompiledRenameRequest,
    MatrixCreateRequest,
    MatrixGroupsRequest,
    MatrixLateJoinerRequest,
    MatrixReopenRequest,
    MatrixSettingsRequest,
    PerformancePolicyUpdate,
    PtmGenerateRequest,
    PtmJobCreate,
    PtmPdfRequest,
    PtmRequestCreate,
    PtmRequestDecision,
    PtmShareRequest,
    PtmUpdateRequest,
)
from app.modules.analytics.services import compiled_rank_export as cexport
from app.modules.analytics.services import compiled_rank_service as crs
from app.modules.analytics.services import matrix_export
from app.modules.analytics.services import matrix_service as mx
from app.modules.analytics.services import perf_job_service as jobs
from app.modules.analytics.services import ptm_request_service as ptm_req
from app.modules.analytics.services import ptm_service as ptm
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.analytics.services import performance_service as svc
from app.modules.auth.permissions.rbac import require_roles

router = APIRouter(prefix="/performance", tags=["performance"])

_viewer = require_roles(pol.VIEW_ROLES)


async def _scope(current_user: dict = Depends(_viewer), session: AsyncSession = Depends(get_db)) -> pol.PerfScope:
    return await pol.resolve_scope(session, current_user)


@router.get("/me")
async def me(
    branch_id: uuid.UUID | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    """What the caller may do (drives which cards/buttons the UI shows)."""
    out = {"is_admin": scope.is_admin, "batch_ids": scope.filter()}
    if branch_id is not None:
        eff = await pol.resolve(session, branch_id)
        out |= {"ptm_request_approval": eff.ptm_request_approval,
                "matrix_auto_close_days": eff.matrix_auto_close_days,
                "background_from": jobs.BACKGROUND_FROM}
    return out


@router.get("/batches")
async def batches(
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await svc.batch_list(session, scope, branch_id)


@router.get("/students/search")
async def search_students(
    branch_id: uuid.UUID = Query(...),
    q: str = Query("", max_length=80),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await svc.search(session, scope, branch_id, q)


@router.get("/students/{student_id}")
async def student_profile(
    student_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await svc.student_profile(session, scope, branch_id, student_id, date_from, date_to)


@router.get("/batches/{batch_id}")
async def batch_analysis(
    batch_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await svc.batch_analysis(session, scope, branch_id, batch_id, date_from, date_to)


@router.get("/academy")
async def academy_analysis(
    branch_id: uuid.UUID = Query(...),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await svc.academy_analysis(session, scope, branch_id, date_from, date_to)


# ── policy ──────────────────────────────────────────────────────────────────


@router.get("/policy")
async def get_policy(
    branch_id: uuid.UUID = Query(...),
    batch_id: uuid.UUID | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    """Settings view (admin) or one batch's effective policy (anyone in scope —
    teachers can see the mode but not change it)."""
    if batch_id is not None:
        scope.require_batch(batch_id)
        return (await pol.resolve(session, branch_id, batch_id)).to_dict()
    scope.require_admin()
    return await pol.settings_view(session, branch_id)


@router.put("/policy/global")
async def put_global_policy(
    body: PerformancePolicyUpdate,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    scope.require_admin()
    await pol.save_policy(session, branch_id, None, body.model_dump(exclude_unset=True), scope.user_id)
    return await pol.settings_view(session, branch_id)


@router.put("/policy/batches/{batch_id}")
async def put_batch_policy(
    batch_id: uuid.UUID,
    body: PerformancePolicyUpdate,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    scope.require_admin()
    await pol.save_policy(session, branch_id, batch_id, body.model_dump(exclude_unset=True), scope.user_id)
    return await pol.settings_view(session, branch_id)


@router.delete("/policy/batches/{batch_id}")
async def delete_batch_policy(
    batch_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    scope.require_admin()
    await pol.clear_batch_policy(session, branch_id, batch_id, scope.user_id)
    return await pol.settings_view(session, branch_id)


# ── compiled rank lists (Module 2) ──────────────────────────────────────────

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def _export(result: dict, fmt: str, list_name: str | None) -> Response:
    base = cexport.safe_filename(list_name or f"Compiled_{result['batch']['name']}")
    if fmt == "xlsx":
        return Response(cexport.xlsx(result, list_name), media_type=_XLSX,
                        headers={"Content-Disposition": f'attachment; filename="{base}.xlsx"'})
    data = await cexport.pdf(result, brand=get_settings().ACADEMY_BRAND_NAME, list_name=list_name)
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{base}.pdf"'})


@router.get("/batches/{batch_id}/tests")
async def compiled_test_picker(
    batch_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await crs.test_picker(session, scope, branch_id, batch_id, date_from, date_to)


@router.post("/compiled/preview")
async def compiled_preview(
    body: CompiledRankRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await crs.preview(session, scope, branch_id, body.batch_id, body.test_ids, body.absent_mode)


@router.post("/compiled/preview/export")
async def compiled_preview_export(
    body: CompiledRankRequest,
    branch_id: uuid.UUID = Query(...),
    format: str = Query("xlsx", pattern="^(pdf|xlsx)$"),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    result = await crs.preview(session, scope, branch_id, body.batch_id, body.test_ids, body.absent_mode)
    return await _export(result, format, body.name)


@router.get("/compiled")
async def compiled_list(
    branch_id: uuid.UUID = Query(...),
    batch_id: uuid.UUID | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await crs.list_saved(session, scope, branch_id, batch_id)


@router.post("/compiled")
async def compiled_save(
    body: CompiledRankRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await crs.save(session, scope, branch_id, body.batch_id, body.test_ids, body.absent_mode, body.name or "")


@router.get("/compiled/{list_id}")
async def compiled_get(
    list_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await crs.get(session, scope, branch_id, list_id)


@router.post("/compiled/{list_id}/regenerate")
async def compiled_regenerate(
    list_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    apply: bool = Query(False),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await crs.regenerate(session, scope, branch_id, list_id, apply=apply)


@router.post("/compiled/{list_id}/duplicate")
async def compiled_duplicate(
    list_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await crs.duplicate(session, scope, branch_id, list_id)


@router.patch("/compiled/{list_id}")
async def compiled_rename(
    list_id: uuid.UUID,
    body: CompiledRenameRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await crs.rename(session, scope, branch_id, list_id, body.name)


@router.delete("/compiled/{list_id}", status_code=204)
async def compiled_delete(
    list_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    await crs.delete(session, scope, branch_id, list_id)
    return Response(status_code=204)


@router.get("/compiled/{list_id}/export")
async def compiled_export(
    list_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    format: str = Query("xlsx", pattern="^(pdf|xlsx)$"),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    saved = await crs.get(session, scope, branch_id, list_id)
    return await _export(saved["result"], format, saved["name"])


# ── PTM reports (Module 3) ──────────────────────────────────────────────────


@router.get("/ptm/batches/{batch_id}/summary")
async def ptm_batch_summary(
    batch_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    preset: str | None = Query(None, pattern="^(1m|2m)$"),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    start, end = await ptm.period(session, branch_id, preset, date_from, date_to)
    return await ptm.batch_summary(session, scope, branch_id, batch_id, start, end)


@router.post("/ptm")
async def ptm_generate(
    body: PtmGenerateRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    start, end = await ptm.period(session, branch_id, body.preset, body.date_from, body.date_to)
    return await ptm.generate(session, scope, branch_id, body.batch_id, body.student_ids or None, start, end)


@router.get("/ptm")
async def ptm_list(
    branch_id: uuid.UUID = Query(...),
    batch_id: uuid.UUID | None = Query(None),
    student_id: uuid.UUID | None = Query(None),
    inbox: bool = Query(False),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm.list_reports(session, scope, branch_id, batch_id=batch_id, student_id=student_id, inbox=inbox)


def _pdf_response(data: bytes, filename: str) -> Response:
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


async def _ptm_pdf(session, scope, branch_id, ids: list[uuid.UUID], cover: bool) -> Response:
    rows = await ptm.rows_for_pdf(session, scope, branch_id, ids)
    data, name = await ptm.pdf_bytes(rows, cover=cover)
    return _pdf_response(data, name)


@router.post("/ptm/pdf")
async def ptm_batch_pdf(
    body: PtmPdfRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await _ptm_pdf(session, scope, branch_id, body.report_ids, body.cover)


# PTM requests (approval workflow) and background jobs. Registered before
# /ptm/{report_id} so "requests"/"jobs" are never parsed as a report id.


@router.get("/ptm/requests")
async def ptm_requests(
    branch_id: uuid.UUID = Query(...),
    state: str | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm_req.list_requests(session, scope, branch_id, state)


@router.post("/ptm/requests")
async def ptm_request_create(
    body: PtmRequestCreate,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    start, end = await ptm.period(session, branch_id, body.preset, body.date_from, body.date_to)
    return await ptm_req.create(session, scope, branch_id, body.batch_id, body.student_ids, start, end, body.reason)


@router.post("/ptm/requests/{request_id}/approve")
async def ptm_request_approve(
    request_id: uuid.UUID,
    body: PtmRequestDecision,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm_req.approve(session, scope, branch_id, request_id, body.note)


@router.post("/ptm/requests/{request_id}/reject")
async def ptm_request_reject(
    request_id: uuid.UUID,
    body: PtmRequestDecision,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm_req.reject(session, scope, branch_id, request_id, body.note)


@router.post("/ptm/requests/{request_id}/cancel")
async def ptm_request_cancel(
    request_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm_req.cancel(session, scope, branch_id, request_id)


@router.get("/ptm/jobs")
async def ptm_jobs(
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await jobs.list_jobs(session, scope, branch_id)


@router.post("/ptm/jobs", status_code=status.HTTP_202_ACCEPTED)
async def ptm_job_create(
    body: PtmJobCreate,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    start, end = await ptm.period(session, branch_id, body.preset, body.date_from, body.date_to)
    return await jobs.create_ptm_job(session, scope, branch_id, body.batch_id, body.student_ids, start, end,
                                     cover=body.cover)


@router.get("/ptm/jobs/{job_id}")
async def ptm_job_get(
    job_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await jobs.get(session, scope, branch_id, job_id)


@router.get("/ptm/jobs/{job_id}/download")
async def ptm_job_download(
    job_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    data, name = await jobs.download(session, scope, branch_id, job_id)
    return _pdf_response(data, name)


@router.get("/ptm/{report_id}")
async def ptm_get(
    report_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    view: str = Query("teacher", pattern="^(teacher|parent)$"),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm.get(session, scope, branch_id, report_id, view)


@router.patch("/ptm/{report_id}")
async def ptm_update(
    report_id: uuid.UUID,
    body: PtmUpdateRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm.update(session, scope, branch_id, report_id, body.model_dump(exclude_unset=True))


@router.post("/ptm/{report_id}/regenerate")
async def ptm_regenerate(
    report_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm.regenerate(session, scope, branch_id, report_id)


@router.get("/ptm/{report_id}/share-targets")
async def ptm_share_targets(
    report_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm.share_targets(session, scope, branch_id, report_id)


@router.post("/ptm/{report_id}/share")
async def ptm_share(
    report_id: uuid.UUID,
    body: PtmShareRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await ptm.share(session, scope, branch_id, report_id, body.user_id)


@router.delete("/ptm/{report_id}", status_code=204)
async def ptm_delete(
    report_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    await ptm.delete(session, scope, branch_id, report_id)
    return Response(status_code=204)


@router.get("/ptm/{report_id}/pdf")
async def ptm_pdf(
    report_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await _ptm_pdf(session, scope, branch_id, [report_id], False)


# ── MATRIX competition (Module 4) ───────────────────────────────────────────


@router.get("/matrix")
async def matrix_list(
    branch_id: uuid.UUID = Query(...),
    batch_id: uuid.UUID | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.list_competitions(session, scope, branch_id, batch_id)


@router.post("/matrix")
async def matrix_create(
    body: MatrixCreateRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.create(session, scope, branch_id, body.model_dump())


@router.get("/matrix/teachers/{batch_id}")
async def matrix_teachers(
    batch_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.share_targets(session, scope, branch_id, batch_id)


@router.get("/matrix/{comp_id}")
async def matrix_get(
    comp_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.get(session, scope, branch_id, comp_id)


@router.patch("/matrix/{comp_id}")
async def matrix_settings(
    comp_id: uuid.UUID,
    body: MatrixSettingsRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.update_settings(session, scope, branch_id, comp_id, body.model_dump(exclude_unset=True))


@router.delete("/matrix/{comp_id}", status_code=204)
async def matrix_delete(
    comp_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    await mx.delete(session, scope, branch_id, comp_id)
    return Response(status_code=204)


@router.put("/matrix/{comp_id}/groups")
async def matrix_save_groups(
    comp_id: uuid.UUID,
    body: MatrixGroupsRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.save_groups(session, scope, branch_id, comp_id, [g.model_dump() for g in body.groups])


@router.get("/matrix/{comp_id}/suggest")
async def matrix_suggest(
    comp_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.suggest_groups(session, scope, branch_id, comp_id)


@router.post("/matrix/{comp_id}/lock")
async def matrix_lock(
    comp_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.lock(session, scope, branch_id, comp_id)


@router.post("/matrix/{comp_id}/unlock")
async def matrix_unlock(
    comp_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.unlock(session, scope, branch_id, comp_id)


@router.post("/matrix/{comp_id}/late-joiner")
async def matrix_late_joiner(
    comp_id: uuid.UUID,
    body: MatrixLateJoinerRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.add_late_joiner(session, scope, branch_id, comp_id, body.group_id, body.student_id)


@router.post("/matrix/{comp_id}/close")
async def matrix_close(
    comp_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.close(session, scope, branch_id, comp_id)


@router.post("/matrix/{comp_id}/reopen")
async def matrix_reopen(
    comp_id: uuid.UUID,
    body: MatrixReopenRequest,
    branch_id: uuid.UUID = Query(...),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    return await mx.reopen(session, scope, branch_id, comp_id, body.reason)


@router.get("/matrix/{comp_id}/certificate")
async def matrix_certificate(
    comp_id: uuid.UUID,
    branch_id: uuid.UUID = Query(...),
    group_id: uuid.UUID | None = Query(None),
    scope: pol.PerfScope = Depends(_scope),
    session: AsyncSession = Depends(get_db),
):
    comp = await mx.get(session, scope, branch_id, comp_id)
    winners = comp["winners"]
    if comp["state"] != "CLOSED" or not winners:
        raise HTTPException(status.HTTP_409_CONFLICT, "A certificate is available once a winner is declared")
    w = next((x for x in winners if group_id is None or x["group_id"] == str(group_id)), None)
    if w is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That group did not win")
    data = await matrix_export.certificate_pdf(comp, w, brand=get_settings().ACADEMY_BRAND_NAME)
    name = cexport.safe_filename(f"MATRIX_{w['name']}")
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}_certificate.pdf"'})
