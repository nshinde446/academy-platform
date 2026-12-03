"""Academic Performance suite — /performance/* (docs/academic-performance-suite.md).

HTTP only: every route resolves the caller's batch scope server-side (teachers
see assigned batches only) and delegates to the services.
"""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import get_settings

from app.core.database.session import get_db
from app.modules.analytics.schemas.analytics_schemas import (
    CompiledRankRequest,
    CompiledRenameRequest,
    PerformancePolicyUpdate,
)
from app.modules.analytics.services import compiled_rank_export as cexport
from app.modules.analytics.services import compiled_rank_service as crs
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.analytics.services import performance_service as svc
from app.modules.auth.permissions.rbac import require_roles

router = APIRouter(prefix="/performance", tags=["performance"])

_viewer = require_roles(pol.VIEW_ROLES)


async def _scope(current_user: dict = Depends(_viewer), session: AsyncSession = Depends(get_db)) -> pol.PerfScope:
    return await pol.resolve_scope(session, current_user)


@router.get("/me")
async def me(scope: pol.PerfScope = Depends(_scope)):
    """What the caller may do (drives which cards/buttons the UI shows)."""
    return {"is_admin": scope.is_admin, "batch_ids": scope.filter()}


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
