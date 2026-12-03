"""Module 1 — Student Analytics (PRD §3): student profile, batch analysis,
academy analysis. Read-only; every figure comes from ``performance_engine``.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.repositories import performance_repository as repo
from app.modules.analytics.services import performance_data as pdata
from app.modules.analytics.services import performance_engine as pe
from app.modules.analytics.services import performance_policy_service as pol

MAX_RANGE_DAYS = 400
BANDS = [(0, 25), (25, 50), (50, 75), (75, 100)]


def _period(today: date, date_from: date | None, date_to: date | None) -> tuple[date, date]:
    start, end = pdata.default_period(today)
    start = date_from or start
    end = date_to or end
    if start > end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "From date is after To date")
    if (end - start).days > MAX_RANGE_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Pick a period of at most {MAX_RANGE_DAYS} days")
    return start, end


def _policy_out(eff: pol.EffectivePolicy, batch_name: str | None = None) -> dict:
    src = eff.sources.get("absent_mode", "default")
    where = {"batch": f"batch {batch_name}" if batch_name else "batch", "global": "academy setting",
             "default": "default", "list": "this list", "competition": "this competition"}.get(src, src)
    return {**eff.to_dict(), "mode_source_label": f"from {where}"}


def _person(student_id: uuid.UUID, names: dict[uuid.UUID, str], value: float | None) -> dict | None:
    if value is None:
        return None
    return {"student_id": student_id, "name": names.get(student_id, "—"), "pct": pe.r1(value)}


def _batch_test_stats(
    test: pe.TestMeta, members: list[repo.StudentRow], results: dict, mode: str
) -> dict:
    """One test from one batch's point of view (PRD §3.5 batch analysis)."""
    names = {m.id: m.name for m in members}
    rows = [(m.id, results.get(m.id, {}).get(test.id)) for m in members]
    rows = [(sid, r) for sid, r in rows if r is not None]
    att = [(sid, pe.pct(r.marks, test.max_marks)) for sid, r in rows if r.attended]
    att = [(sid, p) for sid, p in att if p is not None]
    vals = [p for _, p in att]
    if mode == "A":
        avg = mean(vals + [0.0] * (len(rows) - len(att))) if rows else None
    else:
        avg = mean(vals) if vals else None
    top = max(att, key=lambda x: x[1]) if att else None
    low = min(att, key=lambda x: x[1]) if att else None
    return {
        "test_id": test.id, "name": test.name, "date": test.date, "max_marks": test.max_marks,
        "conducted": len(rows), "attended": len(att),
        "attendance_pct": pe.r1(len(att) / len(rows) * 100) if rows else None,
        "avg_pct": pe.r1(avg),
        "topper": {**_person(top[0], names, top[1]), "marks": next(r.marks for s, r in rows if s == top[0])} if top else None,
        "lowest": {**_person(low[0], names, low[1]), "marks": next(r.marks for s, r in rows if s == low[0])} if low else None,
    }


# ── student profile ─────────────────────────────────────────────────────────


async def student_profile(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, student_id: uuid.UUID,
    date_from: date | None = None, date_to: date | None = None,
) -> dict:
    st, visible = await pol.require_student(session, scope, branch_id, student_id)
    today = await pdata.local_today(session, branch_id)
    start, end = _period(today, date_from, date_to)
    batch_names = dict(await repo.batches(session, branch_id, visible))
    primary = visible[0]
    eff = await pol.resolve(session, branch_id, primary)
    mode = eff.absent_mode

    data = await pdata.load(session, branch_id, visible, start, end,
                            enrollment_floor={st.id: st.enrollment_date})
    tests = [t for t in data.valid_tests]
    mine = data.results.get(st.id, {})
    members = await repo.batch_members(session, branch_id, visible)
    peers: set[uuid.UUID] = {m.id for ms in members.values() for m in ms}

    agg = pe.aggregate(tests, mine)
    test_rows = []
    for t in tests:
        r = mine.get(t.id)
        if r is None:
            continue
        tv = data.test(t.id)
        bid = next((b for b in visible if tv and b in tv.batch_ids), primary)
        batch_peers = {m.id for m in members.get(bid, [])} or peers
        peer_pcts = [
            pe.pct(data.results[s][t.id].marks, t.max_marks)
            for s in batch_peers
            if t.id in data.results.get(s, {}) and data.results[s][t.id].attended
        ]
        peer_pcts = [p for p in peer_pcts if p is not None]
        my_pct = pe.pct(r.marks, t.max_marks) if r.attended else None
        rank = (1 + sum(1 for p in peer_pcts if p > my_pct + 1e-9)) if my_pct is not None else None
        test_rows.append({
            "test_id": t.id, "name": t.name, "date": t.date, "max_marks": t.max_marks,
            "attended": r.attended, "marks": r.marks, "pct": pe.r1(my_pct),
            "subjects": [
                {"subject": s, "max": mx, "marks": r.subject_marks.get(s) if r.attended else None,
                 "pct": pe.r1(pe.pct(r.subject_marks.get(s), mx)) if r.attended else None}
                for s, mx in t.subject_max.items()
            ],
            "batch_id": bid, "batch_name": batch_names.get(bid, "—"),
            "batch_rank": rank, "batch_attended": len(peer_pcts),
            "batch_avg_pct": pe.r1(mean(peer_pcts)) if peer_pcts else None,
            "percentile": pe.r1(pe.percentile(my_pct, peer_pcts)) if my_pct is not None else None,
        })

    pts = pe.series(tests, mine)
    attended_pcts = [p for _, p in pts if p is not None]
    flat = eff.t("trend_flat_pp")
    subject_names = sorted({s for t in tests for s in t.subject_max})
    subjects = []
    for s in subject_names:
        spts = pe.series(tests, mine, subject=s)
        if not spts:
            continue
        sagg = pe.aggregate(tests, mine, subject=s)
        svals = [p for _, p in spts if p is not None]
        subjects.append({
            "subject": s,
            "points": [{"test_id": t.id, "name": t.name, "date": t.date, "pct": pe.r1(p)} for t, p in spts],
            "avg_pct": pe.r1(sagg.metric(mode)),
            "trend": pe.trend_label(svals, flat_pp=flat),
        })
    no_subject_tests = sum(1 for t in tests if t.id in mine and not t.subject_max)

    # Class attendance (biometric day ledger), weekly, for the attendance-vs-marks view.
    days = (await repo.daily_attendance(session, branch_id, [st.id], start, end)).get(st.id, {})
    class_pct = (sum(1 for v in days.values() if v) / len(days) * 100) if days else None
    weeks: dict[date, list[bool]] = defaultdict(list)
    for d, present in days.items():
        weeks[d - timedelta(days=d.weekday())].append(present)
    avm = []
    for t, p in pts:
        wk = t.date - timedelta(days=t.date.weekday()) if t.date else None
        wdays = weeks.get(wk, []) if wk else []
        avm.append({
            "test_id": t.id, "name": t.name, "date": t.date, "attended": p is not None,
            "pct": pe.r1(p),
            "week_class_attendance_pct": pe.r1(sum(wdays) / len(wdays) * 100) if wdays else None,
        })

    test_att = agg.attendance_pct
    band = pe.attendance_band(test_att, high=eff.t("attendance_high"), medium=eff.t("attendance_medium"))
    trend = pe.trend_label(attended_pcts, flat_pp=flat)
    indicator = None
    if band:
        msg = {
            ("Low", "falling"): "Attendance is low and marks are falling — attendance is the first thing to fix.",
            ("Low", "flat"): "Marks are holding despite low attendance; regular attendance should lift them.",
            ("Low", "rising"): "Marks are rising even with low attendance.",
        }.get((band, trend or ""))
        if msg is None:
            msg = {
                "falling": "Attendance is fine but marks are falling — look at study habits and weak subjects.",
                "rising": "Good attendance and rising marks.",
                "flat": "Good attendance; marks are steady.",
            }.get(trend or "", "Not enough tests yet to see a trend.")
        indicator = {"attendance_band": band, "marks_trend": trend, "message": msg}

    return {
        "student": {
            "id": st.id, "name": st.name, "roll": st.roll, "enrollment_date": st.enrollment_date,
            "batches": [{"id": b, "name": batch_names.get(b, "—")} for b in visible],
        },
        "period": {"from": start, "to": end},
        "policy": _policy_out(eff, batch_names.get(primary)),
        "tiles": {
            "conducted": agg.conducted, "attended": agg.attended,
            "missed": agg.conducted - agg.attended,
            "attendance_pct": pe.r1(test_att),
            "average_pct": pe.r1(agg.metric(mode)),
            "class_attendance_pct": pe.r1(class_pct),
            "normalised": agg.normalised,
        },
        "tests": test_rows,
        "missed": [{"test_id": r["test_id"], "name": r["name"], "date": r["date"]} for r in test_rows if not r["attended"]],
        "trend": {
            "points": [{"test_id": t.id, "name": t.name, "date": t.date, "pct": pe.r1(p)} for t, p in pts],
            "label": trend if len(attended_pcts) >= 2 else None,
            "change_pp": pe.r1(pe.fitted_change(attended_pcts)) if len(attended_pcts) >= 2 else None,
        },
        "subjects": subjects,
        "tests_without_subject_marks": no_subject_tests,
        "attendance_vs_marks": {"points": avm, "indicator": indicator},
        "warnings": data.warnings,
    }


# ── batch analysis ──────────────────────────────────────────────────────────


async def batch_analysis(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, batch_id: uuid.UUID,
    date_from: date | None = None, date_to: date | None = None,
) -> dict:
    scope.require_batch(batch_id)
    found = await repo.batches(session, branch_id, [batch_id])
    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found")
    batch_name = found[0][1]
    today = await pdata.local_today(session, branch_id)
    start, end = _period(today, date_from, date_to)
    eff = await pol.resolve(session, branch_id, batch_id)
    mode = eff.absent_mode
    members = (await repo.batch_members(session, branch_id, [batch_id])).get(batch_id, [])
    data = await pdata.load(session, branch_id, [batch_id], start, end,
                            enrollment_floor={m.id: m.enrollment_date for m in members})
    tests = data.tests_for_batch(batch_id)
    names = {m.id: m.name for m in members}
    flat = eff.t("trend_flat_pp")

    per_test = [_batch_test_stats(t, members, data.results, mode) for t in tests]

    students = []
    for m in members:
        res = data.results.get(m.id, {})
        agg = pe.aggregate(tests, res)
        vals = [p for _, p in pe.series(tests, res) if p is not None]
        students.append({
            "student_id": m.id, "name": m.name, "roll": m.roll,
            "conducted": agg.conducted, "attended": agg.attended,
            "attendance_pct": pe.r1(agg.attendance_pct),
            "avg_pct": pe.r1(agg.metric(mode)),
            "latest_pct": pe.r1(agg.latest_pct),
            "trend": pe.trend_label(vals, flat_pp=flat),
            "attendance_band": pe.attendance_band(agg.attendance_pct, high=eff.t("attendance_high"), medium=eff.t("attendance_medium")),
        })
    students.sort(key=lambda s: (s["avg_pct"] is None, -(s["avg_pct"] or 0), s["name"].lower()))

    scored = [s for s in students if s["attended"] and s["avg_pct"] is not None]
    avgs = [s["avg_pct"] for s in scored]
    dist = []
    for lo, hi in BANDS:
        n = sum(1 for v in avgs if (lo <= v < hi) or (hi == 100 and v == 100))
        dist.append({"band": f"{lo}-{hi}", "count": n})

    subj_rows = []
    for s in sorted({x for t in tests for x in t.subject_max}):
        per_student = []
        for m in members:
            a = pe.aggregate(tests, data.results.get(m.id, {}), subject=s)
            if a.attended:
                per_student.append((m.id, a.metric(mode)))
        per_student = [(i, v) for i, v in per_student if v is not None]
        if not per_student:
            continue
        hi_ = max(per_student, key=lambda x: x[1])
        lo_ = min(per_student, key=lambda x: x[1])
        subj_rows.append({
            "subject": s, "avg_pct": pe.r1(mean(v for _, v in per_student)),
            "highest": _person(hi_[0], names, hi_[1]), "lowest": _person(lo_[0], names, lo_[1]),
            "tests": sum(1 for t in tests if s in t.subject_max),
        })
    strongest = max(subj_rows, key=lambda r: r["avg_pct"])["subject"] if subj_rows else None
    weakest = min(subj_rows, key=lambda r: r["avg_pct"])["subject"] if len(subj_rows) > 1 else None

    total_rows = sum(t["conducted"] for t in per_test)
    total_att = sum(t["attended"] for t in per_test)
    return {
        "batch": {"id": batch_id, "name": batch_name},
        "period": {"from": start, "to": end},
        "policy": _policy_out(eff, batch_name),
        "kpis": {
            "students": len(members), "tests": len(tests),
            "avg_pct": pe.r1(mean(avgs)) if avgs else None,
            "attendance_pct": pe.r1(total_att / total_rows * 100) if total_rows else None,
            "topper": {"student_id": scored[0]["student_id"], "name": scored[0]["name"], "pct": scored[0]["avg_pct"]} if scored else None,
            "lowest": {"student_id": scored[-1]["student_id"], "name": scored[-1]["name"], "pct": scored[-1]["avg_pct"]} if scored else None,
        },
        "tests": per_test,
        "subjects": subj_rows, "strongest_subject": strongest, "weakest_subject": weakest,
        "tests_without_subject_marks": sum(1 for t in tests if not t.subject_max),
        "distribution": dist,
        "students": students,
        "warnings": data.warnings,
    }


# ── academy analysis (admin) ────────────────────────────────────────────────


async def academy_analysis(
    session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
    date_from: date | None = None, date_to: date | None = None,
) -> dict:
    scope.require_admin()
    today = await pdata.local_today(session, branch_id)
    start, end = _period(today, date_from, date_to)
    eff = await pol.resolve(session, branch_id)
    mode = eff.absent_mode
    batch_list = await repo.batches(session, branch_id)
    bids = [b for b, _ in batch_list]
    members = await repo.batch_members(session, branch_id, bids)
    data = await pdata.load(session, branch_id, None, start, end)

    subjects_all: set[str] = set()
    out_batches = []
    month_vals: dict[str, list[float]] = defaultdict(list)
    overall_subj: dict[str, list[float]] = defaultdict(list)
    for bid, bname in batch_list:
        tests = data.tests_for_batch(bid)
        ms = members.get(bid, [])
        if not tests or not ms:
            continue
        avgs, tops = [], []
        att_rows = att_hits = 0
        subj: dict[str, list[float]] = defaultdict(list)
        for m in ms:
            res = data.results.get(m.id, {})
            a = pe.aggregate(tests, res)
            att_rows += a.conducted
            att_hits += a.attended
            if a.attended and a.metric(mode) is not None:
                avgs.append(a.metric(mode))
            for s in {x for t in tests for x in t.subject_max}:
                sa = pe.aggregate(tests, res, subject=s)
                if sa.attended and sa.metric(mode) is not None:
                    subj[s].append(sa.metric(mode))
        for t in tests:
            st = _batch_test_stats(t, ms, data.results, mode)
            if st["topper"]:
                tops.append(st["topper"]["pct"])
            if st["avg_pct"] is not None and t.date:
                month_vals[t.date.strftime("%Y-%m")].append(st["avg_pct"])
        subjects_all |= set(subj)
        for s, v in subj.items():
            overall_subj[s].extend(v)
        out_batches.append({
            "batch_id": bid, "batch_name": bname, "students": len(ms), "tests": len(tests),
            "avg_pct": pe.r1(mean(avgs)) if avgs else None,
            "attendance_pct": pe.r1(att_hits / att_rows * 100) if att_rows else None,
            "topper_pct": pe.r1(max(tops)) if tops else None,
            "subjects": {s: pe.r1(mean(v)) for s, v in subj.items()},
        })
    out_batches.sort(key=lambda b: (b["avg_pct"] is None, -(b["avg_pct"] or 0)))
    return {
        "period": {"from": start, "to": end},
        "policy": _policy_out(eff),
        "subjects": sorted(subjects_all),
        "batches": out_batches,
        "overall_subjects": {s: pe.r1(mean(v)) for s, v in overall_subj.items()},
        "monthly": [{"month": k, "avg_pct": pe.r1(mean(v))} for k, v in sorted(month_vals.items())],
        "warnings": data.warnings,
    }


# ── pickers ─────────────────────────────────────────────────────────────────


async def batch_list(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID) -> list[dict]:
    """Batches the caller may analyse, with member and test counts (all time)."""
    rows = await repo.batches(session, branch_id, scope.filter())
    bids = [b for b, _ in rows]
    members = await repo.batch_members(session, branch_id, bids)
    tests = await repo.tests_for_batches(session, branch_id, bids)
    counts: dict[uuid.UUID, int] = defaultdict(int)
    for t in tests:
        for b in t.batch_ids:
            counts[b] += 1
    return [
        {"batch_id": b, "batch_name": n, "students": len(members.get(b, [])), "tests": counts.get(b, 0)}
        for b, n in rows
    ]


async def search(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, q: str) -> list[dict]:
    if len(q.strip()) < 2:
        return []
    return [
        {"student_id": s.id, "name": s.name, "roll": s.roll, "batch_id": bid, "batch_name": bname}
        for s, bid, bname in await repo.search_students(session, branch_id, q, scope.filter())
    ]
