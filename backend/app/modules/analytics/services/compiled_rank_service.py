"""Module 2 — Compiled Rank List (PRD §4).

Several tests of ONE batch ranked together under an absent mode. A preview is
computed live; a saved list stores an immutable JSON snapshot plus the mode,
parameters, engine version and a fingerprint of each test's results, so:

* reopening shows exactly what was saved,
* "Underlying data changed — regenerate" is computed (fingerprints differ),
* a deleted test is shown as "Removed",
* "Regenerate" recomputes with the latest data and reports rank changes.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.models.analytics_models import CompiledRankList
from app.modules.analytics.repositories import performance_repository as repo
from app.modules.analytics.services import performance_data as pdata
from app.modules.analytics.services import performance_engine as pe
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.audit.services import audit_service

TIE_BREAK_TEXT = (
    "Ties broken by: priority subject %, then tests attended, then % in the most "
    "recent test; still tied = same rank (1, 2, 2, 4)."
)
TIE_STEP_LABELS = {
    "priority_subject": "Priority subject",
    "tests_attended": "Tests attended",
    "latest_test": "Most recent test",
    "shared": "Exact tie (shared rank)",
}


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _cells(tests: list[pe.TestMeta], res: dict, subject: str | None) -> list[dict]:
    """One cell per included test: marks, AB, or NA (not conducted — joined later)."""
    out = []
    for t in tests:
        r = res.get(t.id)
        if r is None:
            out.append({"state": "NA"})
            continue
        if subject is None:
            mx, m = t.max_marks, (r.marks if r.attended else None)
        else:
            if subject not in t.subject_max:
                out.append({"state": "NA"})
                continue
            mx = t.subject_max[subject]
            m = r.subject_marks.get(subject) if r.attended else None
        if not r.attended:
            out.append({"state": "AB"})
        elif m is None:
            out.append({"state": "NO_MARK"})  # attended, no section mark
        else:
            out.append({"state": "OK", "marks": m, "pct": pe.r1(pe.pct(m, mx))})
    return out


def _table(
    tests: list[pe.TestMeta], members: list[repo.StudentRow], results: dict,
    mode: str, eff: pol.EffectivePolicy, subject: str | None,
) -> list[dict]:
    inputs = []
    by_id = {m.id: m for m in members}
    for m in members:
        res = results.get(m.id, {})
        agg = pe.aggregate(tests, res, subject=subject)
        if agg.conducted == 0:
            continue  # none of these tests counted for them (joined later)
        prio = [] if subject else [
            pe.aggregate(tests, res, subject=s).metric(mode) for s in eff.priority_subjects
        ]
        inputs.append(pe.RankInput(m.id, m.name, agg, prio))
    ranked = pe.rank_students(inputs, mode, min_attendance_pct=eff.min_rank_attendance_pct)
    rows = []
    for r in ranked:
        a = r.agg
        rows.append({
            "rank": r.rank,
            "status": r.status,
            "student_id": str(r.student_id),
            "name": r.name,
            "roll": by_id[r.student_id].roll,
            "cells": _cells(tests, results.get(r.student_id, {}), subject),
            "total": pe.r2(a.total(mode)),
            "max_applicable": pe.r2(a.max_applicable(mode)),
            "pct": pe.r2(a.metric(mode)),
            "attended": a.attended,
            "conducted": a.conducted,
            "remarks": r.reason,
            "tie_break": TIE_STEP_LABELS.get(r.tie_break or ""),
        })
    return rows


async def compute(
    session: AsyncSession, branch_id: uuid.UUID, batch_id: uuid.UUID,
    test_ids: list[uuid.UUID], eff: pol.EffectivePolicy, *, generated_by: str,
) -> tuple[dict, dict[str, str]]:
    """(result, fingerprints). The result is JSON-safe (stored as the snapshot)."""
    ids = list(dict.fromkeys(test_ids))
    if len(ids) < 2:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Pick at least 2 tests — for one test use its own rank list.")
    batch = await repo.batches(session, branch_id, [batch_id])
    if not batch:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found")
    members = (await repo.batch_members(session, branch_id, [batch_id])).get(batch_id, [])
    data = await pdata.load(session, branch_id, [batch_id], date.min, date.max, test_ids=ids,
                            enrollment_floor={m.id: m.enrollment_date for m in members})
    found = {t.meta.id for t in data.tests}
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Every test must belong to this batch.")
    excluded = [
        {"test_id": str(t.meta.id), "name": t.meta.name, "date": _iso(t.meta.date), "reason": t.void_reason}
        for t in data.tests if t.void
    ]
    tests = data.valid_tests
    if not tests:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "None of the selected tests has results yet.")
    mode = eff.absent_mode
    subjects = sorted({s for t in tests for s in t.subject_max})
    dates = [t.date for t in tests if t.date]
    result = {
        "batch": {"id": str(batch_id), "name": batch[0][1]},
        "tests": [
            {"test_id": str(t.id), "name": t.name, "date": _iso(t.date), "max_marks": t.max_marks,
             "subjects": [{"subject": s, "max": mx} for s, mx in t.subject_max.items()]}
            for t in tests
        ],
        "excluded_tests": excluded,
        "period": {"from": _iso(min(dates)) if dates else None, "to": _iso(max(dates)) if dates else None},
        "mode": mode,
        "mode_label": eff.mode_label,
        "mode_source": eff.sources.get("absent_mode", "default"),
        "min_rank_attendance_pct": eff.min_rank_attendance_pct,
        "priority_subjects": eff.priority_subjects,
        "tie_break": TIE_BREAK_TEXT,
        "normalised": len({t.max_marks for t in tests}) > 1,
        "total_max": pe.r2(sum(t.max_marks for t in tests)),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": generated_by,
        "engine_version": pe.ENGINE_VERSION,
        "overall": _table(tests, members, data.results, mode, eff, None),
        "subjects": [
            {"subject": s,
             "tests": [str(t.id) for t in tests if s in t.subject_max],
             "rows": _table([t for t in tests if s in t.subject_max], members, data.results, mode, eff, s)}
            for s in subjects
        ],
    }
    # subject tables only carry cells for tests that have that subject
    return result, {k: v for k, v in data.fingerprints().items() if k in {str(i) for i in ids}}


async def _effective(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, batch_id: uuid.UUID,
    mode: str | None,
) -> pol.EffectivePolicy:
    eff = await pol.resolve(session, branch_id, batch_id)
    if mode and mode != eff.absent_mode:
        if not scope.is_admin:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an admin can change the absent mode for a list")
        eff = await pol.resolve(session, branch_id, batch_id, override_mode=mode, override_source="list")
    return eff


# ── picker ──────────────────────────────────────────────────────────────────


async def test_picker(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, batch_id: uuid.UUID,
    date_from: date | None, date_to: date | None,
) -> list[dict]:
    scope.require_batch(batch_id)
    today = await pdata.local_today(session, branch_id)
    start, end = date_from or date(today.year, today.month, 1), date_to or today
    data = await pdata.load(session, branch_id, [batch_id], start, end)
    return [
        {"test_id": t.meta.id, "name": t.meta.name, "date": t.meta.date, "max_marks": t.meta.max_marks,
         "results": t.result_count, "attended": t.attended_count,
         "subjects": list(t.meta.subject_max), "void_reason": t.void_reason}
        for t in data.tests if batch_id in t.batch_ids
    ]


# ── preview / save / read ───────────────────────────────────────────────────


async def preview(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
    batch_id: uuid.UUID, test_ids: list[uuid.UUID], mode: str | None,
) -> dict:
    scope.require_batch(batch_id)
    eff = await _effective(session, scope, branch_id, batch_id, mode)
    names = await repo.user_names(session, [scope.user_id])
    result, _ = await compute(session, branch_id, batch_id, test_ids, eff,
                              generated_by=names.get(scope.user_id, "—"))
    return result


def _summary(row: CompiledRankList, names: dict, batch_names: dict) -> dict:
    snap = row.snapshot or {}
    return {
        "id": row.id, "name": row.name, "batch_id": row.batch_id,
        "batch_name": batch_names.get(row.batch_id, snap.get("batch", {}).get("name", "—")),
        "tests": len(row.test_ids or []), "mode": row.absent_mode,
        "period": snap.get("period"), "students": len(snap.get("overall", [])),
        "created_by": row.created_by, "created_by_name": names.get(row.created_by, "—"),
        "created_at": row.created_at, "generated_at": row.generated_at,
    }


async def save(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
    batch_id: uuid.UUID, test_ids: list[uuid.UUID], mode: str | None, name: str,
) -> dict:
    scope.require_batch(batch_id)
    name = (name or "").strip()
    if not 2 <= len(name) <= 200:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give the list a name (2–200 characters)")
    eff = await _effective(session, scope, branch_id, batch_id, mode)
    names = await repo.user_names(session, [scope.user_id])
    result, fps = await compute(session, branch_id, batch_id, test_ids, eff,
                                generated_by=names.get(scope.user_id, "—"))
    row = CompiledRankList(
        branch_id=branch_id, batch_id=batch_id, name=name, absent_mode=eff.absent_mode,
        test_ids=[str(i) for i in dict.fromkeys(test_ids)],
        params={"mode_source": eff.sources.get("absent_mode"),
                "min_rank_attendance_pct": eff.min_rank_attendance_pct,
                "priority_subjects": eff.priority_subjects},
        snapshot=result, fingerprints=fps, engine_version=pe.ENGINE_VERSION,
        generated_at=datetime.now(timezone.utc), created_by=scope.user_id, updated_by=scope.user_id,
    )
    session.add(row)
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="CREATE", table_name="compiled_rank_lists",
        record_id=row.id, new_values={"name": name, "tests": row.test_ids, "mode": row.absent_mode},
        branch_id=branch_id,
    )
    return await get(session, scope, branch_id, row.id)


async def _load_row(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, list_id: uuid.UUID) -> CompiledRankList:
    row = await repo.compiled_list(session, branch_id, list_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "List not found")
    scope.require_batch(row.batch_id)
    return row


async def list_saved(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, batch_id: uuid.UUID | None,
) -> list[dict]:
    if batch_id is not None:
        scope.require_batch(batch_id)
    rows = await repo.compiled_lists(session, branch_id, scope.filter(), batch_id)
    names = await repo.user_names(session, [r.created_by for r in rows])
    batch_names = dict(await repo.batches(session, branch_id, list({r.batch_id for r in rows})))
    return [_summary(r, names, batch_names) for r in rows]


async def _status(session: AsyncSession, branch_id: uuid.UUID, row: CompiledRankList) -> dict:
    """Banners: data changed since saving, removed tests, current policy differs."""
    tids = [uuid.UUID(t) for t in row.test_ids]
    data = await pdata.load(session, branch_id, [row.batch_id], date.min, date.max, test_ids=tids)
    current = data.fingerprints()
    removed = [t for t in row.test_ids if t not in current]
    changed = [t for t in row.test_ids if t in current and current[t] != (row.fingerprints or {}).get(t)]
    eff = await pol.resolve(session, branch_id, row.batch_id)
    return {
        "data_changed": bool(changed),
        "changed_tests": changed,
        "removed_tests": removed,
        "current_mode": eff.absent_mode,
        "mode_differs": eff.absent_mode != row.absent_mode,
    }


async def get(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, list_id: uuid.UUID) -> dict:
    row = await _load_row(session, scope, branch_id, list_id)
    names = await repo.user_names(session, [row.created_by])
    batch_names = dict(await repo.batches(session, branch_id, [row.batch_id]))
    return {
        **_summary(row, names, batch_names),
        "can_delete": scope.is_admin or row.created_by == scope.user_id,
        "status": await _status(session, branch_id, row),
        "result": row.snapshot,
    }


def diff(old: dict, new: dict) -> list[dict]:
    """Per-student rank / % changes between two results (regenerate-and-compare)."""
    before = {r["student_id"]: r for r in old.get("overall", [])}
    after = {r["student_id"]: r for r in new.get("overall", [])}
    out = []
    for sid in before.keys() | after.keys():
        a, b = before.get(sid), after.get(sid)
        if a and b and a["rank"] == b["rank"] and a["pct"] == b["pct"] and a["status"] == b["status"]:
            continue
        out.append({
            "student_id": sid, "name": (b or a)["name"],
            "old_rank": a["rank"] if a else None, "new_rank": b["rank"] if b else None,
            "old_pct": a["pct"] if a else None, "new_pct": b["pct"] if b else None,
            "change": "added" if not a else "removed" if not b else "changed",
        })
    out.sort(key=lambda d: (d["new_rank"] is None, d["new_rank"] or 0, d["name"]))
    return out


async def regenerate(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, list_id: uuid.UUID, *, apply: bool,
) -> dict:
    """Recompute with the latest data using the list's own mode (the snapshot
    rule). ``apply`` replaces the stored snapshot; otherwise just a preview."""
    row = await _load_row(session, scope, branch_id, list_id)
    current = {t.meta.id for t in (await pdata.load(
        session, branch_id, [row.batch_id], date.min, date.max,
        test_ids=[uuid.UUID(t) for t in row.test_ids])).tests}
    tids = [uuid.UUID(t) for t in row.test_ids if uuid.UUID(t) in current]
    eff = await pol.resolve(session, branch_id, row.batch_id, override_mode=row.absent_mode, override_source="list")
    names = await repo.user_names(session, [scope.user_id])
    result, fps = await compute(session, branch_id, row.batch_id, tids, eff,
                                generated_by=names.get(scope.user_id, "—"))
    changes = diff(row.snapshot or {}, result)
    if apply:
        row.snapshot, row.fingerprints = result, fps
        row.test_ids = [str(t) for t in tids]
        row.generated_at = datetime.now(timezone.utc)
        row.engine_version = pe.ENGINE_VERSION
        row.updated_by = scope.user_id
        await session.flush()
        await audit_service.log_action(
            session, user_id=scope.user_id, action="UPDATE", table_name="compiled_rank_lists",
            record_id=row.id, new_values={"regenerated": True, "changes": len(changes)}, branch_id=branch_id,
        )
    return {"changes": changes, "result": result, "applied": apply}


async def duplicate(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, list_id: uuid.UUID) -> dict:
    row = await _load_row(session, scope, branch_id, list_id)
    copy = CompiledRankList(
        branch_id=branch_id, batch_id=row.batch_id, name=f"{row.name} (copy)"[:200],
        absent_mode=row.absent_mode, test_ids=list(row.test_ids), params=dict(row.params or {}),
        snapshot=row.snapshot, fingerprints=dict(row.fingerprints or {}),
        engine_version=row.engine_version, generated_at=row.generated_at,
        created_by=scope.user_id, updated_by=scope.user_id,
    )
    session.add(copy)
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="CREATE", table_name="compiled_rank_lists",
        record_id=copy.id, new_values={"duplicate_of": str(row.id)}, branch_id=branch_id,
    )
    return await get(session, scope, branch_id, copy.id)


async def rename(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, list_id: uuid.UUID, name: str) -> dict:
    row = await _load_row(session, scope, branch_id, list_id)
    name = (name or "").strip()
    if not 2 <= len(name) <= 200:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give the list a name (2–200 characters)")
    old = row.name
    row.name = name
    row.updated_by = scope.user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="UPDATE", table_name="compiled_rank_lists",
        record_id=row.id, old_values={"name": old}, new_values={"name": name}, branch_id=branch_id,
    )
    return await get(session, scope, branch_id, row.id)


async def delete(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, list_id: uuid.UUID) -> None:
    """Admin: any list. Teacher: only lists they created (PRD permission matrix)."""
    row = await _load_row(session, scope, branch_id, list_id)
    if not scope.is_admin and row.created_by != scope.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can delete only lists you created")
    row.is_deleted = True
    row.updated_by = scope.user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="DELETE", table_name="compiled_rank_lists",
        record_id=row.id, old_values={"name": row.name}, branch_id=branch_id,
    )
