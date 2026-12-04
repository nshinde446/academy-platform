"""Module 3 — PTM (Parent-Teacher Meeting) report (PRD §5).

One batch-wide load feeds every student's report (and the batch summary), so a
100-student batch costs the same handful of queries as one student.

A generated report freezes a JSON snapshot (engine version + per-test
fingerprints), so the meeting shows exactly what was generated and "Outdated —
regenerate" is computed. Teacher edits (talking point, private notes, outcome,
PDF toggles) are separate columns and survive regeneration.

The Parent View is redacted ON THE SERVER (``parent_view``): no other
students' names, no internal flag colour/rule, no private notes. The PDF is
built from the same redacted view, so nothing internal can leak into print.
"""

from __future__ import annotations

import copy
import uuid
from collections.abc import Awaitable, Callable
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from statistics import mean

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config.settings import get_settings

from app.modules.analytics.models.analytics_models import PtmReport
from app.modules.analytics.repositories import performance_repository as repo
from app.modules.analytics.services import compiled_rank_export as cexport
from app.modules.analytics.services import compiled_rank_service as crs
from app.modules.analytics.services import performance_data as pdata
from app.modules.analytics.services import performance_engine as pe
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.analytics.services import ptm_export
from app.modules.audit.services import audit_service
from app.modules.teacher_portal.services.workflow_common import notify

STATES = ("GENERATED", "SHARED", "DISCUSSED")
FLAG_ORDER = {"red": 0, "amber": 1, "grey": 2, "green": 3}
MAX_PERIOD_DAYS = 190
MAX_BATCH_GENERATE = 250


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def report_code(report_id: uuid.UUID) -> str:
    return f"PTM-{report_id.hex[:8].upper()}"


async def period(session: AsyncSession, branch_id: uuid.UUID, preset: str | None,
                 date_from: date | None, date_to: date | None) -> tuple[date, date]:
    """'1m' / '2m' presets (PRD §5.3) or a custom range (max ~6 months)."""
    today = await pdata.local_today(session, branch_id)
    if date_from or date_to:
        end = date_to or today
        start = date_from or (end - timedelta(days=30))
    else:
        months = 2 if preset == "2m" else 1
        end, start = today, today - timedelta(days=round(months * 30.44))
    if start > end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "'From' must be on or before 'to'")
    if (end - start).days > MAX_PERIOD_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Pick a period of 6 months or less")
    return start, end


# ── batch context: one load for the whole batch ─────────────────────────────


@dataclass
class _Ctx:
    batch_id: uuid.UUID
    batch_name: str
    start: date
    end: date
    eff: pol.EffectivePolicy
    members: list[repo.StudentRow]
    data: pdata.PerfData
    tests: list[pe.TestMeta]
    days: dict[uuid.UUID, dict[date, bool]]
    standing: dict[str, dict]           # student_id(str) -> compiled row
    ranked_count: int
    batch_avg_pct: float | None
    top3: list[dict]
    test_pcts: dict[uuid.UUID, list[float]]                 # test -> attended pcts
    subject_pcts: dict[tuple[uuid.UUID, str], list[float]]  # (test, subject) -> pcts


async def _context(session: AsyncSession, branch_id: uuid.UUID, batch_id: uuid.UUID,
                   start: date, end: date) -> _Ctx:
    batch = await repo.batches(session, branch_id, [batch_id])
    if not batch:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found")
    members = (await repo.batch_members(session, branch_id, [batch_id])).get(batch_id, [])
    data = await pdata.load(session, branch_id, [batch_id], start, end,
                            enrollment_floor={m.id: m.enrollment_date for m in members})
    tests = data.tests_for_batch(batch_id)
    eff = await pol.resolve(session, branch_id, batch_id)
    days = await repo.daily_attendance(session, branch_id, [m.id for m in members], start, end)

    rows = crs._table(tests, members, data.results, eff.absent_mode, eff, None) if tests else []
    ranked = [r for r in rows if r["status"] == "RANKED"]
    pcts = [r["pct"] for r in ranked if r["pct"] is not None]
    test_pcts: dict[uuid.UUID, list[float]] = defaultdict(list)
    subject_pcts: dict[tuple[uuid.UUID, str], list[float]] = defaultdict(list)
    for t in tests:
        for res in data.results.values():
            r = res.get(t.id)
            if not r or not r.attended:
                continue
            p = pe.pct(r.marks, t.max_marks)
            if p is not None:
                test_pcts[t.id].append(p)
            for s, mx in t.subject_max.items():
                sp = pe.pct(r.subject_marks.get(s), mx)
                if sp is not None:
                    subject_pcts[(t.id, s)].append(sp)
    return _Ctx(
        batch_id=batch_id, batch_name=batch[0][1], start=start, end=end, eff=eff,
        members=members, data=data, tests=tests, days=days,
        standing={r["student_id"]: r for r in rows}, ranked_count=len(ranked),
        batch_avg_pct=pe.r1(mean(pcts)) if pcts else None,
        top3=[{"rank": r["rank"], "name": r["name"], "pct": r["pct"]} for r in ranked if r["rank"] <= 3],
        test_pcts=test_pcts, subject_pcts=subject_pcts,
    )


def _week(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _build(ctx: _Ctx, st: repo.StudentRow) -> dict:
    """The full (teacher) report for one student — JSON-safe."""
    eff, mode = ctx.eff, ctx.eff.absent_mode
    res = ctx.data.results.get(st.id, {})
    mine = [t for t in ctx.tests if t.id in res]          # conducted for this student
    agg = pe.aggregate(ctx.tests, res)

    test_rows = []
    for t in mine:
        r = res[t.id]
        p = pe.pct(r.marks, t.max_marks) if r.attended else None
        peers = ctx.test_pcts.get(t.id, [])
        test_rows.append({
            "test_id": str(t.id), "name": t.name, "date": _iso(t.date), "max_marks": t.max_marks,
            "attended": r.attended, "marks": r.marks if r.attended else None, "pct": pe.r1(p),
            "batch_avg_pct": pe.r1(mean(peers)) if peers else None,
            "rank": (1 + sum(1 for x in peers if x > p + 1e-9)) if p is not None else None,
            "of": len(peers),
        })

    subjects = []
    for s in sorted({s for t in mine for s in t.subject_max}):
        pts = []
        for t in mine:
            if s not in t.subject_max:
                continue
            r = res[t.id]
            peers = ctx.subject_pcts.get((t.id, s), [])
            pts.append({
                "name": t.name, "date": _iso(t.date),
                "pct": pe.r1(pe.pct(r.subject_marks.get(s), t.subject_max[s])) if r.attended else None,
                "attended": r.attended,
                "batch_avg_pct": pe.r1(mean(peers)) if peers else None,
            })
        sagg = pe.aggregate(ctx.tests, res, subject=s)
        bavg = [p["batch_avg_pct"] for p in pts if p["batch_avg_pct"] is not None]
        subjects.append({
            "subject": s, "points": pts, "avg_pct": pe.r1(sagg.metric(mode)),
            "batch_avg_pct": pe.r1(mean(bavg)) if bavg else None,
        })

    # attendance: class (biometric ledger) when available, else test attendance
    days = ctx.days.get(st.id, {})
    weeks: dict[date, list[bool]] = defaultdict(list)
    for d, present in days.items():
        weeks[_week(d)].append(present)
    klass = None
    if days:
        present = sum(1 for v in days.values() if v)
        klass = {
            "present": present, "absent": len(days) - present,
            "pct": pe.r1(present / len(days) * 100),
            "weekly": [{"week": _iso(w), "pct": pe.r1(sum(v) / len(v) * 100)} for w, v in sorted(weeks.items())],
        }
    test_att = agg.attendance_pct
    basis, att_pct = ("class", klass["pct"]) if klass else ("test", pe.r1(test_att))

    avm, corr = [], []
    for t in mine:
        r = res[t.id]
        p = pe.pct(r.marks, t.max_marks) if r.attended else None
        wk = weeks.get(_week(t.date), []) if t.date else []
        wpct = sum(wk) / len(wk) * 100 if wk else None
        avm.append({"name": t.name, "date": _iso(t.date), "pct": pe.r1(p), "attended": r.attended,
                    "week_class_attendance_pct": pe.r1(wpct)})
        if p is not None and wpct is not None:
            corr.append((wpct >= 100 - 1e-9, p))

    pcts = [pe.pct(res[t.id].marks, t.max_marks) for t in mine if res[t.id].attended]
    pcts = [p for p in pcts if p is not None]
    weakest = min((s for s in subjects if s["avg_pct"] is not None), key=lambda s: s["avg_pct"], default=None)
    flag = pe.ptm_flag(
        pcts, att_pct, attendance_low=eff.t("ptm_attendance_low"), falling_pp=eff.t("ptm_falling_pp"),
        flat_pp=eff.t("trend_flat_pp"), weakest_subject=weakest["subject"] if weakest else None,
        attendance_source=basis,
    )

    messages = []
    if st.enrollment_date and ctx.start <= st.enrollment_date <= ctx.end:
        messages.append(f"Joined the batch on {st.enrollment_date.strftime('%d %b %Y')} — "
                        "only tests after joining are counted.")
    if not klass:
        messages.append("No class attendance recorded for this period — test attendance is shown instead.")
    if not mine:
        messages.append("No tests were held for this student in this period.")
    elif not pcts:
        messages.append("No marks to show — every test in this period was missed.")

    row = ctx.standing.get(str(st.id))
    standing = None
    if row:
        standing = {
            "rank": row["rank"], "status": row["status"], "remarks": row["remarks"],
            "of": ctx.ranked_count, "pct": row["pct"], "total": row["total"],
            "max_applicable": row["max_applicable"], "attended": row["attended"], "conducted": row["conducted"],
            "batch_avg_pct": ctx.batch_avg_pct, "top3": ctx.top3,
        }
    return {
        "student": {"id": str(st.id), "name": st.name, "roll": st.roll, "joined": _iso(st.enrollment_date)},
        "batch": {"id": str(ctx.batch_id), "name": ctx.batch_name},
        "period": {"from": _iso(ctx.start), "to": _iso(ctx.end)},
        "mode": mode, "mode_label": eff.mode_label,
        "mode_note": "AB tests excluded from average." if mode == "B" else "AB tests counted as 0.",
        "standing": standing,
        "tests": test_rows,
        "compact": len(test_rows) > 8,
        "subjects": subjects,
        "attendance": {
            "basis": basis, "pct": att_pct,
            "tests_conducted": agg.conducted, "tests_attended": agg.attended,
            "test_attendance_pct": pe.r1(test_att), "class": klass,
            "missed": [{"name": r["name"], "date": r["date"]} for r in test_rows if not r["attended"]],
        },
        "attendance_vs_marks": {"points": avm, "sentence": pe.correlation_sentence(corr)},
        "insight": {
            "color": flag.color, "code": flag.code, "status": flag.status,
            "talking_point": flag.talking_point, "why": flag.why,
            "change_pp": pe.r1(pe.fitted_change(pcts)) if len(pcts) >= 2 else None,
            "weakest_subject": weakest["subject"] if weakest else None,
        },
        "messages": messages,
        "excluded_tests": [
            {"name": t.meta.name, "date": _iso(t.meta.date), "reason": t.void_reason}
            for t in ctx.data.tests if t.void and ctx.batch_id in t.batch_ids
        ],
        "thresholds": {"attendance_low": eff.t("ptm_attendance_low"), "falling_pp": eff.t("ptm_falling_pp")},
        "engine_version": pe.ENGINE_VERSION,
    }


def _fingerprints(ctx: _Ctx) -> dict[str, str]:
    return {k: v for k, v in ctx.data.fingerprints().items()}


# ── batch summary (compute on read) ─────────────────────────────────────────


async def batch_summary(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, batch_id: uuid.UUID,
    start: date, end: date,
) -> dict:
    """Every student with their flag — to decide whom to meet first (PRD §5.4.5)."""
    scope.require_batch(batch_id)
    ctx = await _context(session, branch_id, batch_id, start, end)
    latest: dict[uuid.UUID, PtmReport] = {}
    for r in await repo.ptm_reports(session, branch_id, None, batch_id=batch_id):
        latest.setdefault(r.student_id, r)   # newest first
    out = []
    for m in ctx.members:
        rep = _build(ctx, m)
        ins, att, std = rep["insight"], rep["attendance"], rep["standing"] or {}
        last = latest.get(m.id)
        out.append({
            "student_id": m.id, "name": m.name, "roll": m.roll,
            "color": ins["color"], "status": ins["status"], "code": ins["code"], "why": ins["why"],
            "average_pct": std.get("pct"), "rank": std.get("rank"),
            "attendance_pct": att["pct"], "attendance_basis": att["basis"],
            "tests_attended": att["tests_attended"], "tests_conducted": att["tests_conducted"],
            "latest_report": {"id": last.id, "state": last.state, "generated_at": last.generated_at,
                              "period_from": last.period_from, "period_to": last.period_to} if last else None,
        })
    out.sort(key=lambda r: (FLAG_ORDER[r["color"]], r["name"].lower()))
    counts = {c: sum(1 for r in out if r["color"] == c) for c in FLAG_ORDER}
    return {
        "batch": {"id": batch_id, "name": ctx.batch_name},
        "period": {"from": start, "to": end},
        "mode_label": ctx.eff.mode_label,
        "tests": len(ctx.tests), "counts": counts, "students": out,
        "warnings": ctx.data.warnings,
    }


# ── generate / list / read ──────────────────────────────────────────────────


def _summary(row: PtmReport, names: dict, batch_names: dict) -> dict:
    snap = row.snapshot or {}
    return {
        "id": row.id, "code": report_code(row.id),
        "student_id": row.student_id, "student_name": snap.get("student", {}).get("name", "—"),
        "batch_id": row.batch_id,
        "batch_name": batch_names.get(row.batch_id, snap.get("batch", {}).get("name", "—")),
        "period_from": row.period_from, "period_to": row.period_to,
        "state": row.state, "flag_color": row.flag_color, "mode": row.absent_mode,
        "status_label": snap.get("insight", {}).get("status"),
        "generated_at": row.generated_at,
        "created_by": row.created_by, "created_by_name": names.get(row.created_by, "—"),
        "shared_with": row.shared_with, "shared_with_name": names.get(row.shared_with) if row.shared_with else None,
        "shared_at": row.shared_at, "discussed_at": row.discussed_at,
    }


async def require_generate_allowed(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID) -> None:
    """With request approval switched on (PRD 5.3), teachers send a request
    instead of generating directly. Admins are never blocked."""
    if scope.is_admin:
        return
    if (await pol.resolve(session, branch_id)).ptm_request_approval:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Your academy needs admin approval for PTM reports — send a request instead")


async def generate(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, batch_id: uuid.UUID,
    student_ids: list[uuid.UUID] | None, start: date, end: date,
    *, enforce_approval: bool = True, share_with: uuid.UUID | None = None,
    progress: Callable[[int, int], Awaitable[None]] | None = None,
) -> list[dict]:
    """Generate (and save) reports — one student, several, or the whole batch.

    ``share_with`` shares every new report with that teacher (approved request);
    ``progress(done, total)`` is awaited every few reports (background jobs)."""
    scope.require_batch(batch_id)
    if enforce_approval:
        await require_generate_allowed(session, scope, branch_id)
    ctx = await _context(session, branch_id, batch_id, start, end)
    by_id = {m.id: m for m in ctx.members}
    if student_ids:
        missing = [s for s in student_ids if s not in by_id]
        if missing:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Every student must be a current member of this batch")
        targets = [by_id[s] for s in dict.fromkeys(student_ids)]
    else:
        targets = list(ctx.members)
    if not targets:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This batch has no students")
    if len(targets) > MAX_BATCH_GENERATE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Generate at most {MAX_BATCH_GENERATE} reports at a time")
    fps = _fingerprints(ctx)
    now = datetime.now(timezone.utc)
    names = await repo.user_names(session, [scope.user_id])
    rows = []
    for i, st in enumerate(targets):
        if progress is not None and i and i % 10 == 0:
            await progress(i, len(targets))
        snap = _build(ctx, st)
        snap["generated_by"] = names.get(scope.user_id, "—")
        snap["data_as_of"] = now.isoformat()
        row = PtmReport(
            branch_id=branch_id, batch_id=batch_id, student_id=st.id, period_from=start, period_to=end,
            state="GENERATED", absent_mode=ctx.eff.absent_mode, flag_color=snap["insight"]["color"],
            snapshot=snap, fingerprints=fps, engine_version=pe.ENGINE_VERSION, generated_at=now,
            created_by=scope.user_id, updated_by=scope.user_id,
        )
        if share_with is not None:
            row.shared_with, row.shared_at, row.state = share_with, now, "SHARED"
        session.add(row)
        rows.append(row)
    await session.flush()
    if progress is not None:
        await progress(len(targets), len(targets))
    if share_with is not None:
        await notify(
            session, branch_id=branch_id, user_id=share_with,
            record_type="ptm_report" if len(rows) == 1 else "ptm_reports",
            record_id=rows[0].id if len(rows) == 1 else batch_id,
            message=(f"PTM report of {rows[0].snapshot['student']['name']} ({ctx.batch_name}) is ready for you"
                     if len(rows) == 1 else f"{len(rows)} PTM reports for {ctx.batch_name} are ready for you"),
            actor_user_id=scope.user_id,
        )
    await audit_service.log_action(
        session, user_id=scope.user_id, action="CREATE", table_name="ptm_reports",
        record_id=rows[0].id, new_values={"batch_id": str(batch_id), "students": len(rows),
                                          "from": _iso(start), "to": _iso(end)},
        branch_id=branch_id,
    )
    batch_names = {batch_id: ctx.batch_name}
    return [_summary(r, names, batch_names) for r in rows]


async def list_reports(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, *,
    batch_id: uuid.UUID | None = None, student_id: uuid.UUID | None = None, inbox: bool = False,
) -> list[dict]:
    if batch_id is not None:
        scope.require_batch(batch_id)
    rows = await repo.ptm_reports(
        session, branch_id, scope.filter(), batch_id=batch_id, student_id=student_id,
        shared_with=scope.user_id if inbox else None,
    )
    names = await repo.user_names(session, [r.created_by for r in rows] + [r.shared_with for r in rows])
    batch_names = dict(await repo.batches(session, branch_id, list({r.batch_id for r in rows})))
    return [_summary(r, names, batch_names) for r in rows]


async def _row(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, report_id: uuid.UUID) -> PtmReport:
    row = await repo.ptm_report(session, branch_id, report_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    # an admin-shared report stops being visible once the teacher loses the batch
    scope.require_batch(row.batch_id)
    return row


async def _outdated(session: AsyncSession, branch_id: uuid.UUID, row: PtmReport) -> dict:
    data = await pdata.load(session, branch_id, [row.batch_id], row.period_from, row.period_to)
    now = {k: v for k, v in data.fingerprints().items()}
    old = row.fingerprints or {}
    return {
        "outdated": now != old,
        "changed_tests": sorted(k for k in now if k in old and now[k] != old[k]),
        "new_tests": sorted(k for k in now if k not in old),
        "removed_tests": sorted(k for k in old if k not in now),
    }


def _edits(row: PtmReport) -> dict:
    return {
        "talking_point": row.talking_point, "notes": row.notes, "outcome": row.outcome,
        "include_notes_in_pdf": row.include_notes_in_pdf,
        "include_talking_point_in_pdf": row.include_talking_point_in_pdf,
    }


def parent_view(snap: dict, row: PtmReport, *, for_pdf: bool = False) -> dict:
    """Server-side redaction (PRD §5.6): no other students' names, no internal
    flag colour / rule, no private notes (PDF: notes only if the teacher opted in)."""
    s = copy.deepcopy(snap)
    std = s.get("standing")
    if std:
        std["top3"] = [{"rank": t["rank"], "pct": t["pct"]} for t in std.get("top3", [])]
        std.pop("remarks", None)
    ins = s.get("insight", {})
    suggestion = (row.talking_point or ins.get("talking_point")) if row.include_talking_point_in_pdf else None
    s["insight"] = {"status": ins.get("status"), "suggestion": suggestion}
    s.pop("thresholds", None)
    s.pop("excluded_tests", None)
    s["notes"] = row.notes if (for_pdf and row.include_notes_in_pdf and row.notes) else None
    return s


async def get(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, report_id: uuid.UUID,
    view: str = "teacher",
) -> dict:
    row = await _row(session, scope, branch_id, report_id)
    names = await repo.user_names(session, [row.created_by, row.shared_with])
    batch_names = dict(await repo.batches(session, branch_id, [row.batch_id]))
    base = {**_summary(row, names, batch_names), "status": await _outdated(session, branch_id, row)}
    if view == "parent":
        return {**base, "report": parent_view(row.snapshot or {}, row)}
    return {
        **base, "report": row.snapshot, "edits": _edits(row),
        "can_delete": scope.is_admin or row.created_by == scope.user_id,
        "can_share": scope.is_admin,
    }


# ── teacher workflow ────────────────────────────────────────────────────────


_EDITABLE = {"talking_point", "notes", "outcome", "include_notes_in_pdf", "include_talking_point_in_pdf"}


async def update(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, report_id: uuid.UUID, payload: dict,
) -> dict:
    row = await _row(session, scope, branch_id, report_id)
    old = _edits(row) | {"state": row.state}
    for k, v in payload.items():
        if k in _EDITABLE:
            if isinstance(v, str):
                v = v.strip() or None
                if v and len(v) > 4000:
                    raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Keep text under 4000 characters")
            setattr(row, k, v)
    if payload.get("discussed") is True and row.state != "DISCUSSED":
        row.state, row.discussed_at = "DISCUSSED", datetime.now(timezone.utc)
    elif payload.get("discussed") is False and row.state == "DISCUSSED":
        row.state, row.discussed_at = ("SHARED" if row.shared_with else "GENERATED"), None
    row.updated_by = scope.user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="UPDATE", table_name="ptm_reports", record_id=row.id,
        old_values={k: old[k] for k in ("state", "include_notes_in_pdf", "include_talking_point_in_pdf")},
        new_values={"state": row.state, "fields": sorted(k for k in payload if k in _EDITABLE | {"discussed"})},
        branch_id=branch_id,
    )
    return await get(session, scope, branch_id, report_id)


async def share_targets(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, report_id: uuid.UUID,
) -> list[dict]:
    scope.require_admin()
    row = await _row(session, scope, branch_id, report_id)
    return [{"user_id": u, "name": n} for u, n in await repo.batch_teacher_users(session, row.batch_id)]


async def share(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, report_id: uuid.UUID, user_id: uuid.UUID,
) -> dict:
    """Admin shares a report with a teacher of that batch (appears in their inbox)."""
    scope.require_admin()
    row = await _row(session, scope, branch_id, report_id)
    allowed = {u for u, _ in await repo.batch_teacher_users(session, row.batch_id)}
    if user_id not in allowed:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "Share only with a teacher assigned to this batch")
    row.shared_with, row.shared_at = user_id, datetime.now(timezone.utc)
    if row.state == "GENERATED":
        row.state = "SHARED"
    row.updated_by = scope.user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="UPDATE", table_name="ptm_reports", record_id=row.id,
        new_values={"shared_with": str(user_id), "state": row.state}, branch_id=branch_id,
    )
    snap = row.snapshot or {}
    await notify(
        session, branch_id=branch_id, user_id=user_id, record_type="ptm_report", record_id=row.id,
        message=(f"PTM report of {snap.get('student', {}).get('name', 'a student')} "
                 f"({snap.get('batch', {}).get('name', '')}) was shared with you"),
        actor_user_id=scope.user_id,
    )
    return await get(session, scope, branch_id, report_id)


async def regenerate(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, report_id: uuid.UUID,
) -> dict:
    """Refresh the snapshot with the latest data (same student, batch, period).
    Teacher edits and the workflow state are kept."""
    row = await _row(session, scope, branch_id, report_id)
    ctx = await _context(session, branch_id, row.batch_id, row.period_from, row.period_to)
    st = next((m for m in ctx.members if m.id == row.student_id), None)
    if st is None:
        st = await repo.student(session, branch_id, row.student_id)
        if st is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Student not found")
    names = await repo.user_names(session, [scope.user_id])
    now = datetime.now(timezone.utc)
    snap = _build(ctx, st)
    snap["generated_by"] = names.get(scope.user_id, "—")
    snap["data_as_of"] = now.isoformat()
    old_color = row.flag_color
    row.snapshot, row.fingerprints = snap, _fingerprints(ctx)
    row.flag_color, row.absent_mode = snap["insight"]["color"], ctx.eff.absent_mode
    row.engine_version, row.generated_at, row.updated_by = pe.ENGINE_VERSION, now, scope.user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="UPDATE", table_name="ptm_reports", record_id=row.id,
        old_values={"flag": old_color}, new_values={"flag": row.flag_color, "regenerated": True},
        branch_id=branch_id,
    )
    return await get(session, scope, branch_id, report_id)


async def delete(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, report_id: uuid.UUID) -> None:
    row = await _row(session, scope, branch_id, report_id)
    if not (scope.is_admin or row.created_by == scope.user_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can delete only reports you generated")
    row.is_deleted, row.updated_by = True, scope.user_id
    await session.flush()
    await audit_service.log_action(
        session, user_id=scope.user_id, action="DELETE", table_name="ptm_reports", record_id=row.id,
        old_values={"student_id": str(row.student_id)}, branch_id=branch_id,
    )


async def rows_for_pdf(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, report_ids: list[uuid.UUID],
) -> list[PtmReport]:
    if not report_ids:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Pick at least one report")
    if len(report_ids) > MAX_BATCH_GENERATE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Print at most {MAX_BATCH_GENERATE} reports at a time")
    rows = [await _row(session, scope, branch_id, rid) for rid in dict.fromkeys(report_ids)]
    return sorted(rows, key=lambda r: (r.snapshot or {}).get("student", {}).get("name", "").lower())


async def pdf_bytes(rows: list[PtmReport], *, cover: bool) -> tuple[bytes, str]:
    """Render reports to one PDF (cover page for 2+), plus a download filename."""
    reports = [(parent_view(r.snapshot or {}, r, for_pdf=True), report_code(r.id), r.generated_at.isoformat())
               for r in rows]
    first = rows[0].snapshot or {}
    cov = None
    if cover and len(rows) > 1:
        cov = {"batch": first.get("batch", {}).get("name"), "from": first.get("period", {}).get("from"),
               "to": first.get("period", {}).get("to"), "mode_label": first.get("mode_label")}
    data = await ptm_export.pdf(reports, brand=get_settings().ACADEMY_BRAND_NAME, cover=cov)
    name = (cexport.safe_filename(first.get("student", {}).get("name", "PTM")) if len(rows) == 1
            else cexport.safe_filename(f"PTM_{first.get('batch', {}).get('name', 'batch')}"))
    return data, f"{name}_PTM.pdf"
