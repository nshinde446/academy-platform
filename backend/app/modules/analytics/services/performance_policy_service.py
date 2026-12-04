"""Performance policy (absent mode, ranking + flag thresholds) and access scope.

Policy precedence: competition / list > batch > global > built-in defaults.
Resolution returns each value WITH its source so every output can print
"Absent Mode: B (…) — from batch 12th IMPULSE".

Scope: one server-side gate used by every performance endpoint and export.
Admins (super_admin, branch_admin, academic_head) see every batch; a teacher
sees only batches assigned to them; a floor coordinator only their batches.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.models.analytics_models import PerformancePolicy
from app.modules.analytics.repositories import performance_repository as repo
from app.modules.analytics.services.performance_engine import MODE_LABELS
from app.modules.audit.services import audit_service
from app.modules.auth.repositories import access_repository

ADMIN_ROLES = frozenset({"super_admin", "branch_admin", "academic_head"})
VIEW_ROLES = sorted(ADMIN_ROLES | {"teacher", "floor_coordinator"})

DEFAULT_MODE = "B"
DEFAULT_MIN_RANK_ATTENDANCE = 50.0
DEFAULT_PTM_REQUEST_APPROVAL = False   # PRD 5.3: optional, default off
DEFAULT_MATRIX_AUTO_CLOSE_DAYS = 3     # grace after month end; 0 = admin closes by hand
MAX_MATRIX_AUTO_CLOSE_DAYS = 31
DEFAULT_THRESHOLDS: dict[str, float] = {
    "attendance_high": 85.0,
    "attendance_medium": 70.0,
    "trend_flat_pp": 3.0,
    "ptm_attendance_low": 75.0,
    "ptm_falling_pp": 5.0,
    "matrix_participation_pct": 60.0,
}


# ── access scope ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PerfScope:
    is_admin: bool
    batch_ids: frozenset[uuid.UUID] | None  # None = every batch in the branch
    user_id: uuid.UUID | None = None

    def allows(self, batch_id: uuid.UUID | None) -> bool:
        return self.batch_ids is None or (batch_id is not None and batch_id in self.batch_ids)

    def require_batch(self, batch_id: uuid.UUID) -> None:
        if not self.allows(batch_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This batch is not assigned to you")

    def require_admin(self) -> None:
        if not self.is_admin:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an admin can do this")

    def filter(self) -> list[uuid.UUID] | None:
        return None if self.batch_ids is None else sorted(self.batch_ids)

    def narrow(self, batch_ids: list[uuid.UUID]) -> list[uuid.UUID]:
        return [b for b in batch_ids if self.allows(b)]


async def resolve_scope(session: AsyncSession, current_user: dict) -> PerfScope:
    roles = set(current_user.get("roles", []))
    uid = current_user.get("user_id")
    if ADMIN_ROLES & roles:
        return PerfScope(True, None, uid)
    ids: set[uuid.UUID] = set()
    if "teacher" in roles:
        ids |= await repo.teacher_batch_ids(session, uid)
    if "floor_coordinator" in roles:
        ids |= set(await access_repository.assigned_batch_ids(session, uid))
    if not ({"teacher", "floor_coordinator"} & roles):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")
    return PerfScope(False, frozenset(ids), uid)


async def require_student(
    session: AsyncSession, scope: PerfScope, branch_id: uuid.UUID, student_id: uuid.UUID
) -> tuple[repo.StudentRow, list[uuid.UUID]]:
    """The student plus the batches of theirs the caller may see (403 if none)."""
    st = await repo.student(session, branch_id, student_id)
    if st is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Student not found")
    visible = scope.narrow(await repo.student_batch_ids(session, student_id))
    if not visible:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This student is not in a batch assigned to you")
    return st, visible


# ── policy resolution ────────────────────────────────────────────────────────


@dataclass
class EffectivePolicy:
    absent_mode: str
    min_rank_attendance_pct: float
    priority_subjects: list[str]
    thresholds: dict[str, float]
    sources: dict[str, str] = field(default_factory=dict)
    ptm_request_approval: bool = DEFAULT_PTM_REQUEST_APPROVAL
    matrix_auto_close_days: int = DEFAULT_MATRIX_AUTO_CLOSE_DAYS  # field -> "default" | "global" | "batch" | "list" | "competition"

    @property
    def mode_label(self) -> str:
        return MODE_LABELS[self.absent_mode]

    def t(self, key: str) -> float:
        return float(self.thresholds.get(key, DEFAULT_THRESHOLDS[key]))

    def to_dict(self) -> dict:
        return {
            "absent_mode": self.absent_mode,
            "mode_label": self.mode_label,
            "min_rank_attendance_pct": self.min_rank_attendance_pct,
            "priority_subjects": self.priority_subjects,
            "thresholds": self.thresholds,
            "sources": self.sources,
            "ptm_request_approval": self.ptm_request_approval,
            "matrix_auto_close_days": self.matrix_auto_close_days,
        }


def _apply(eff: EffectivePolicy, row: PerformancePolicy | None, source: str) -> None:
    if row is None:
        return
    if row.absent_mode in ("A", "B"):
        eff.absent_mode = row.absent_mode
        eff.sources["absent_mode"] = source
    if row.min_rank_attendance_pct is not None:
        eff.min_rank_attendance_pct = float(row.min_rank_attendance_pct)
        eff.sources["min_rank_attendance_pct"] = source
    if row.priority_subjects:
        eff.priority_subjects = [str(s) for s in row.priority_subjects]
        eff.sources["priority_subjects"] = source
    for k, v in (row.thresholds or {}).items():
        if k in DEFAULT_THRESHOLDS and v is not None:
            eff.thresholds[k] = float(v)
            eff.sources[f"thresholds.{k}"] = source
    if source == "global":  # academy-wide workflow options never vary per batch
        if row.ptm_request_approval is not None:
            eff.ptm_request_approval = bool(row.ptm_request_approval)
        if row.matrix_auto_close_days is not None:
            eff.matrix_auto_close_days = int(row.matrix_auto_close_days)


async def resolve(
    session: AsyncSession, branch_id: uuid.UUID, batch_id: uuid.UUID | None = None,
    *, override_mode: str | None = None, override_source: str = "list",
) -> EffectivePolicy:
    eff = EffectivePolicy(
        DEFAULT_MODE, DEFAULT_MIN_RANK_ATTENDANCE, [], dict(DEFAULT_THRESHOLDS),
        {"absent_mode": "default", "min_rank_attendance_pct": "default", "priority_subjects": "default"},
    )
    _apply(eff, await repo.policy_row(session, branch_id, None), "global")
    if batch_id is not None:
        _apply(eff, await repo.policy_row(session, branch_id, batch_id), "batch")
    if override_mode in ("A", "B"):
        eff.absent_mode = override_mode
        eff.sources["absent_mode"] = override_source
    return eff


# ── admin edits ──────────────────────────────────────────────────────────────


def _validate(payload: dict) -> dict:
    out: dict = {}
    if "absent_mode" in payload:
        m = payload["absent_mode"]
        if m not in (None, "A", "B"):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Absent mode must be A or B")
        out["absent_mode"] = m
    if "min_rank_attendance_pct" in payload:
        v = payload["min_rank_attendance_pct"]
        if v is not None and not (0 <= float(v) <= 100):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Minimum attendance must be 0–100%")
        out["min_rank_attendance_pct"] = None if v is None else float(v)
    if "priority_subjects" in payload:
        subs = payload["priority_subjects"]
        out["priority_subjects"] = (
            [repo.canonical_subject(s) for s in subs if str(s).strip()] if subs else None
        )
    if "thresholds" in payload:
        th = payload["thresholds"] or {}
        clean: dict[str, float] = {}
        for k, v in th.items():
            if k not in DEFAULT_THRESHOLDS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown threshold: {k}")
            if v is None:
                continue
            if not (0 <= float(v) <= 100):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{k} must be 0–100")
            clean[k] = float(v)
        out["thresholds"] = clean or None
    if "ptm_request_approval" in payload:
        v = payload["ptm_request_approval"]
        out["ptm_request_approval"] = None if v is None else bool(v)
    if "matrix_auto_close_days" in payload:
        v = payload["matrix_auto_close_days"]
        if v is not None and not (0 <= int(v) <= MAX_MATRIX_AUTO_CLOSE_DAYS):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"Auto-close must be 0–{MAX_MATRIX_AUTO_CLOSE_DAYS} days (0 = close by hand)")
        out["matrix_auto_close_days"] = None if v is None else int(v)
    return out


WORKFLOW_OPTIONS = ("ptm_request_approval", "matrix_auto_close_days")


async def save_policy(
    session: AsyncSession, branch_id: uuid.UUID, batch_id: uuid.UUID | None,
    payload: dict, user_id: uuid.UUID,
) -> PerformancePolicy:
    """Create/update the global (batch_id None) or a batch override row. Changing
    the mode never touches stored marks — only how they are calculated."""
    data = _validate(payload)
    if batch_id is not None and any(k in data for k in WORKFLOW_OPTIONS):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Request approval and auto-close are academy-wide settings, not per batch")
    if batch_id is not None and not await repo.batches(session, branch_id, [batch_id]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found")
    row = await repo.policy_row(session, branch_id, batch_id)
    old = None
    if row is None:
        row = PerformancePolicy(branch_id=branch_id, batch_id=batch_id, created_by=user_id)
        session.add(row)
    else:
        old = {k: getattr(row, k) for k in data}
    for k, v in data.items():
        setattr(row, k, v)
    row.updated_by = user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=user_id, action="UPDATE" if old is not None else "CREATE",
        table_name="performance_policies", record_id=row.id,
        old_values=old, new_values={k: v for k, v in data.items()}, branch_id=branch_id,
    )
    return row


async def clear_batch_policy(
    session: AsyncSession, branch_id: uuid.UUID, batch_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    row = await repo.policy_row(session, branch_id, batch_id)
    if row is None:
        return
    row.is_deleted = True
    row.updated_by = user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=user_id, action="DELETE", table_name="performance_policies",
        record_id=row.id, branch_id=branch_id,
    )


async def settings_view(session: AsyncSession, branch_id: uuid.UUID) -> dict:
    """Global effective policy + every batch override (for the settings page)."""
    names = dict(await repo.batches(session, branch_id))
    overrides = []
    for row in await repo.policies(session, branch_id):
        if row.batch_id is None:
            continue
        eff = await resolve(session, branch_id, row.batch_id)
        overrides.append({
            "batch_id": row.batch_id,
            "batch_name": names.get(row.batch_id, "—"),
            "absent_mode": row.absent_mode,
            "min_rank_attendance_pct": row.min_rank_attendance_pct,
            "priority_subjects": row.priority_subjects or [],
            "thresholds": row.thresholds or {},
            "effective": eff.to_dict(),
        })
    overrides.sort(key=lambda o: o["batch_name"].lower())
    return {
        "global": (await resolve(session, branch_id)).to_dict(),
        "defaults": {
            "absent_mode": DEFAULT_MODE,
            "min_rank_attendance_pct": DEFAULT_MIN_RANK_ATTENDANCE,
            "thresholds": DEFAULT_THRESHOLDS,
        },
        "batch_overrides": overrides,
    }
