"""Academic Performance suite — /performance/* (docs/academic-performance-suite.md).

HTTP only: every route resolves the caller's batch scope server-side (teachers
see assigned batches only) and delegates to the services.
"""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database.session import get_db
from app.modules.analytics.schemas.analytics_schemas import PerformancePolicyUpdate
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
