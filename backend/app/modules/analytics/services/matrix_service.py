"""Module 4 — MATRIX competition (PRD §6).

Monthly, batch-wise group competition scored with the shared engine
(``performance_engine.group_score``). The leaderboard is computed on read from
the competition's tests, so re-uploaded marks re-rank automatically; on Close
the final leaderboard and winner(s) are frozen into ``result``.

Lifecycle: DRAFT (groups editable) → Lock & Start → ACTIVE (groups + mode
locked; late joiners may be added to a group with room, earlier tests not
counted) → Close → CLOSED (winner declared). Admin may unlock an ACTIVE
competition only before any test is counted, and reopen a CLOSED one (audited).
"""

from __future__ import annotations

import random
import re
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.models.analytics_models import MatrixCompetition, MatrixGroup, MatrixMember
from app.modules.analytics.repositories import performance_repository as repo
from app.modules.analytics.services import performance_data as pdata
from app.modules.analytics.services import performance_engine as pe
from app.modules.analytics.services import performance_policy_service as pol
from app.modules.audit.services import audit_service
from app.modules.teacher_portal.services.workflow_common import notify

NAME_POOL = (
    "Thunder Tigers", "Brain Blasters", "Quantum Quokkas", "Formula Fighters", "Mad Mathletes",
    "Rocket Rhinos", "Chemistry Cheetahs", "Pythagoras Pirates", "Neuron Ninjas", "Atomic Avengers",
    "Turbo Toppers", "Galaxy Geeks", "Photon Phantoms", "Newton's Nutcrackers", "Einstein's Eagles",
    "Velocity Vikings", "Bonkers Binomials", "Calculus Cobras", "Dynamic Dragons", "Electron Express",
    "Fierce Fibonaccis", "Gravity Gangsters", "Hyper Hydrogens", "Ionic Icons", "Jolly Joules",
    "Kinetic Kings", "Laser Legends", "Mole Mavericks", "Nitro Nerds", "Orbit Outlaws",
    "Proton Panthers", "Quirky Quarks", "Rebel Reactions", "Sigma Slayers", "Tangent Titans",
    "Ultra Unicorns", "Vector Vultures", "Wild Wavelengths", "Xtreme Xenons", "Zesty Zeniths",
)
EMOJIS = ("🐯", "🚀", "⚡", "🧠", "🦄", "🐉", "🔥", "🌟", "🦅", "🐺", "🎯", "🧪")
COLORS = ("#ef4444", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6", "#ec4899", "#14b8a6", "#f97316")
# Basic filter (PRD: "no profanity (basic filter)") — whole-word, case-insensitive.
_BLOCKED = ("idiot", "stupid", "dumb", "loser", "damn", "hell", "crap", "shit", "fuck", "bitch",
            "bastard", "ass", "sex", "porn", "chutiya", "bc", "mc", "kamina", "gandu", "saala")
_BLOCKED_RE = re.compile(r"\b(" + "|".join(_BLOCKED) + r")\b", re.IGNORECASE)
MIN_SMALL = {5: 3, 10: 6}
GROUP_SIZES = (5, 10)
MIN_BATCH = 5

FORMULA = {
    "A": "Option A: group score = sum of every member's marks in all competition tests (AB = 0). "
         "Groups are equal in size, so totals are comparable; % of the group's maximum is also shown.",
    "B": "Option B: group score = total marks earned in attended tests / total marks available in "
         "attended tests × 100 (absent tests are left out, so a group is not punished for absences).",
}


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def month_bounds(month: date) -> tuple[date, date]:
    first = month.replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return first, nxt - timedelta(days=1)


# ── pure rules ──────────────────────────────────────────────────────────────


def plan_sizes(n: int, size: int, plus_one: bool) -> list[int] | None:
    """Group sizes that satisfy PRD §6.6 for ``n`` students, or None.
    All groups = size; if n isn't a multiple, at most ONE smaller group
    (>= 3 for size 5, >= 6 for size 10) or — admin option — ONE group of size+1."""
    if n <= 0:
        return []
    q, r = divmod(n, size)
    if r == 0:
        return [size] * q
    if r >= MIN_SMALL[size]:
        return [size] * q + [r]
    if plus_one and r == 1 and q >= 1:
        return [size + 1] + [size] * (q - 1)
    return None


def layout_issues(sizes: list[int], unassigned: int, size: int, plus_one: bool) -> list[str]:
    """Plain messages saying exactly what to fix before Lock & Start."""
    issues = []
    if unassigned:
        issues.append(f"{unassigned} student{'s are' if unassigned != 1 else ' is'} not in a group yet.")
    if not sizes:
        issues.append("Create at least one group.")
        return issues
    small_min = MIN_SMALL[size]
    empty = sum(1 for s in sizes if s == 0)
    if empty:
        issues.append(f"Remove {empty} empty group{'s' if empty != 1 else ''}.")
    nonempty = [s for s in sizes if s > 0]
    over = [s for s in nonempty if s > size + (1 if plus_one else 0)]
    if over:
        limit = size + (1 if plus_one else 0)
        issues.append(f"{len(over)} group(s) have more than {limit} members.")
    bigger = [s for s in nonempty if s == size + 1] if plus_one else []
    if len(bigger) > 1:
        issues.append(f"Only one group may have {size + 1} members ({len(bigger)} do).")
    smaller = [s for s in nonempty if s < size]
    if len(smaller) > 1:
        issues.append(f"Only one group may have fewer than {size} members ({len(smaller)} do: "
                      f"sizes {', '.join(map(str, sorted(smaller)))}).")
    tiny = [s for s in smaller if s < small_min]
    if tiny:
        issues.append(f"A smaller group needs at least {small_min} members (one has {min(tiny)}).")
    if smaller and bigger:
        issues.append(f"Use either one smaller group or one group of {size + 1}, not both.")
    total = sum(nonempty) + unassigned
    if plan_sizes(total, size, plus_one) is None:
        alt = " Ask the admin to allow one group of " + str(size + 1) + "." if not plus_one and total % size == 1 else ""
        issues.append(f"{total} students can't be split into groups of {size} under the rules "
                      f"(at most one smaller group of {small_min}+).{alt}")
    return issues


def validate_name(name: str) -> str:
    n = re.sub(r"\s+", " ", (name or "")).strip()
    if not 3 <= len(n) <= 30:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Group name '{n}' must be 3–30 characters")
    if _BLOCKED_RE.search(n):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Please choose a different name than '{n}'")
    return n


def snake_fill(ordered: list[uuid.UUID], sizes: list[int]) -> list[list[uuid.UUID]]:
    """Distribute best-first students across groups of given capacities by
    snake order (1..k, k..1, …), skipping full groups — balanced strength."""
    k = len(sizes)
    groups: list[list[uuid.UUID]] = [[] for _ in range(k)]
    order = list(range(k))
    i = 0
    for sid in ordered:
        placed = False
        while not placed:
            rnd, pos = divmod(i, k)
            g = order[pos] if rnd % 2 == 0 else order[k - 1 - pos]
            i += 1
            if len(groups[g]) < sizes[g]:
                groups[g].append(sid)
                placed = True
    return groups


# ── loading / access ────────────────────────────────────────────────────────


async def _comp(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, comp_id: uuid.UUID) -> MatrixCompetition:
    c = await repo.matrix_competition(session, branch_id, comp_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Competition not found")
    scope.require_batch(c.batch_id)
    return c


def _require_state(c: MatrixCompetition, *states: str) -> None:
    if c.state not in states:
        label = {"DRAFT": "draft", "ACTIVE": "active", "CLOSED": "closed"}
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Not allowed while the competition is {label.get(c.state, c.state)}")


async def _audit(session, scope, c, action, old=None, new=None):
    await audit_service.log_action(
        session, user_id=scope.user_id, action=action, table_name="matrix_competitions",
        record_id=c.id, old_values=old, new_values=new, branch_id=c.branch_id,
    )


# ── create / settings ───────────────────────────────────────────────────────


async def create(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, p: dict) -> dict:
    scope.require_admin()
    batch_id: uuid.UUID = p["batch_id"]
    batch = await repo.batches(session, branch_id, [batch_id])
    if not batch:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found")
    month = p["month"].replace(day=1)
    if await repo.matrix_competition_for_month(session, branch_id, batch_id, month):
        raise HTTPException(status.HTTP_409_CONFLICT, "This batch already has a competition for that month")
    members = (await repo.batch_members(session, branch_id, [batch_id])).get(batch_id, [])
    if len(members) < MIN_BATCH:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"A competition needs at least {MIN_BATCH} students (this batch has {len(members)})")
    size = int(p.get("group_size") or 5)
    if size not in GROUP_SIZES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Group size must be 5 or 10")
    eff = await pol.resolve(session, branch_id, batch_id)
    mode = p.get("absent_mode") or eff.absent_mode
    if mode not in ("A", "B"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Absent mode must be A or B")
    first, last = month_bounds(month)
    start, end = p.get("start_date") or first, p.get("end_date") or last
    if start > end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Start must be on or before end")
    teacher = p.get("teacher_user_id")
    if teacher and teacher not in {u for u, _ in await repo.batch_teacher_users(session, batch_id)}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Assign a teacher of this batch")
    rule = p.get("test_rule") or "MONTH"
    test_ids = [str(t) for t in (p.get("test_ids") or [])]
    if rule not in ("MONTH", "MANUAL"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Test rule must be MONTH or MANUAL")
    if rule == "MANUAL":
        await _check_tests(session, branch_id, batch_id, test_ids)
    minp = p.get("min_participation_pct")
    minp = eff.t("matrix_participation_pct") if minp is None else float(minp)
    if not 0 <= minp <= 100:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Participation minimum must be 0–100%")
    c = MatrixCompetition(
        branch_id=branch_id, batch_id=batch_id, month=month,
        name=(p.get("name") or f"MATRIX — {month.strftime('%B %Y')}").strip()[:120],
        group_size=size, allow_plus_one=bool(p.get("allow_plus_one")), absent_mode=mode,
        mode_source="competition" if p.get("absent_mode") else eff.sources.get("absent_mode", "default"),
        min_participation_pct=minp, test_rule=rule, test_ids=test_ids if rule == "MANUAL" else [],
        start_date=start, end_date=end, state="DRAFT", teacher_user_id=teacher,
        created_by=scope.user_id, updated_by=scope.user_id,
    )
    session.add(c)
    await session.flush()
    await _audit(session, scope, c, "CREATE", new={"batch_id": str(batch_id), "month": _iso(month), "mode": mode})
    return await get(session, scope, branch_id, c.id)


async def _check_tests(session, branch_id, batch_id, test_ids: list[str]) -> None:
    if not test_ids:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Pick the tests to include")
    ids = {t.id for t in await repo.tests_for_batches(session, branch_id, [batch_id])}
    if any(uuid.UUID(t) not in ids for t in test_ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Every test must belong to this batch")


_DRAFT_ONLY = {"group_size", "allow_plus_one", "absent_mode", "min_participation_pct", "start_date"}
_ANYTIME = {"name", "test_rule", "test_ids", "end_date", "teacher_user_id"}  # until closed


async def update_settings(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
                          comp_id: uuid.UUID, p: dict) -> dict:
    """Admin edits. Mode/size/participation are draft-only (locked at start);
    the test selection, end date, name and teacher stay editable until Close
    (PRD: a late test may be included manually before closing)."""
    scope.require_admin()
    c = await _comp(session, scope, branch_id, comp_id)
    _require_state(c, "DRAFT", "ACTIVE")
    locked = [k for k in p if k in _DRAFT_ONLY and c.state != "DRAFT"]
    if locked:
        raise HTTPException(status.HTTP_409_CONFLICT, "Mode, group size and participation are locked once started")
    old = {k: str(getattr(c, k)) for k in p if k in _DRAFT_ONLY | _ANYTIME}
    if "group_size" in p and int(p["group_size"]) not in GROUP_SIZES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Group size must be 5 or 10")
    if "absent_mode" in p and p["absent_mode"] not in ("A", "B"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Absent mode must be A or B")
    if "teacher_user_id" in p and p["teacher_user_id"] and p["teacher_user_id"] not in {
        u for u, _ in await repo.batch_teacher_users(session, c.batch_id)
    }:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Assign a teacher of this batch")
    rule = p.get("test_rule", c.test_rule)
    if rule == "MANUAL" and ("test_ids" in p or "test_rule" in p):
        await _check_tests(session, branch_id, c.batch_id, [str(t) for t in p.get("test_ids", c.test_ids)])
    for k, v in p.items():
        if k == "test_ids":
            v = [str(t) for t in v]
        if k == "name":
            v = (v or "").strip()[:120] or c.name
        if k == "absent_mode":
            c.mode_source = "competition"
        if k in _DRAFT_ONLY | _ANYTIME:
            setattr(c, k, v)
    if c.test_rule == "MONTH":
        c.test_ids = []
    if c.start_date > c.end_date:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Start must be on or before end")
    c.updated_by = scope.user_id
    await session.flush()
    await _audit(session, scope, c, "UPDATE", old=old, new={k: str(getattr(c, k)) for k in old})
    return await get(session, scope, branch_id, comp_id)


async def delete(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, comp_id: uuid.UUID) -> None:
    scope.require_admin()
    c = await _comp(session, scope, branch_id, comp_id)
    _require_state(c, "DRAFT")
    c.is_deleted, c.updated_by = True, scope.user_id
    await session.flush()
    await _audit(session, scope, c, "DELETE", old={"name": c.name})


# ── groups ──────────────────────────────────────────────────────────────────


async def _groups_state(session: AsyncSession, c: MatrixCompetition) -> dict:
    groups = await repo.matrix_groups(session, c.id)
    members = await repo.matrix_members(session, c.id)
    batch_now = (await repo.batch_members(session, c.branch_id, [c.batch_id])).get(c.batch_id, [])
    lite = await repo.students_lite(session, c.branch_id, [m.student_id for m in members] + [s.id for s in batch_now])
    placed = {m.student_id for m in members}
    by_group: dict[uuid.UUID, list[MatrixMember]] = {}
    for m in members:
        by_group.setdefault(m.group_id, []).append(m)

    def person(sid: uuid.UUID, m: MatrixMember | None = None) -> dict:
        s = lite.get(sid)
        return {
            "student_id": sid, "name": s.name if s else "—", "roll": s.roll if s else None,
            "counts_from": m.counts_from if m else None,
            "left_on": (m.counts_until if m and m.counts_until else (s.left_on if s else None)),
        }

    gout = [{
        "id": g.id, "name": g.name, "emoji": g.emoji, "color": g.color,
        "members": sorted((person(m.student_id, m) for m in by_group.get(g.id, [])), key=lambda x: x["name"].lower()),
    } for g in groups]
    unassigned = sorted((person(s.id) for s in batch_now if s.id not in placed), key=lambda x: x["name"].lower())
    used = {g.name.lower() for g in groups}
    issues = layout_issues([len(g["members"]) for g in gout], len(unassigned), c.group_size, c.allow_plus_one)
    return {
        "groups": gout,
        "unassigned": unassigned,
        "issues": issues if c.state == "DRAFT" else [],
        "name_pool": [n for n in NAME_POOL if n.lower() not in used],
        "plan": plan_sizes(len(placed) + len(unassigned), c.group_size, c.allow_plus_one),
    }


async def save_groups(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
                      comp_id: uuid.UUID, layout: list[dict]) -> dict:
    """Replace the draft layout. Hard errors (unknown/duplicate student, bad or
    duplicate name) are rejected; sizing problems are saved and reported so a
    teacher can build groups over several sittings — Lock is what enforces them."""
    c = await _comp(session, scope, branch_id, comp_id)
    _require_state(c, "DRAFT")
    batch_now = {s.id for s in (await repo.batch_members(session, branch_id, [c.batch_id])).get(c.batch_id, [])}
    seen_students: set[uuid.UUID] = set()
    seen_names: set[str] = set()
    clean = []
    for i, g in enumerate(layout):
        name = validate_name(g.get("name", ""))
        if name.lower() in seen_names:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Two groups are named '{name}'")
        seen_names.add(name.lower())
        sids = [uuid.UUID(str(s)) for s in g.get("student_ids", [])]
        for s in sids:
            if s not in batch_now:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Every student must be in this batch")
            if s in seen_students:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A student can be in only one group")
            seen_students.add(s)
        clean.append((i, g.get("id"), name, (g.get("emoji") or None), (g.get("color") or None), sids))

    existing = {g.id: g for g in await repo.matrix_groups(session, c.id)}
    keep: set[uuid.UUID] = set()
    group_for: dict[uuid.UUID, uuid.UUID] = {}
    for pos, gid, name, emoji, color, sids in clean:
        gid = uuid.UUID(str(gid)) if gid else None
        g = existing.get(gid) if gid else None
        if g is None:
            g = MatrixGroup(competition_id=c.id, created_by=scope.user_id)
            session.add(g)
        g.name, g.emoji, g.color, g.position, g.updated_by = name, emoji, color, pos, scope.user_id
        await session.flush()
        keep.add(g.id)
        for s in sids:
            group_for[s] = g.id
    for gid, g in existing.items():
        if gid not in keep:
            g.is_deleted = True
    # one member row per (competition, student): move / revive / soft-delete in place
    for m in await repo.matrix_members(session, c.id, include_deleted=True):
        target = group_for.pop(m.student_id, None)
        if target is None:
            m.is_deleted = True
        else:
            m.group_id, m.is_deleted, m.counts_from, m.counts_until = target, False, None, None
        m.updated_by = scope.user_id
    for s, gid in group_for.items():
        session.add(MatrixMember(competition_id=c.id, group_id=gid, student_id=s,
                                 created_by=scope.user_id, updated_by=scope.user_id))
    c.updated_by = scope.user_id
    await session.flush()
    return await get(session, scope, branch_id, comp_id)


async def suggest_groups(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, comp_id: uuid.UUID) -> dict:
    """Balanced assist: snake-draft by average % over the 90 days before the
    start, into sizes that satisfy the rules, with names from the pool. Only a
    proposal — nothing is saved until the teacher saves the layout."""
    c = await _comp(session, scope, branch_id, comp_id)
    _require_state(c, "DRAFT")
    members = (await repo.batch_members(session, branch_id, [c.batch_id])).get(c.batch_id, [])
    sizes = plan_sizes(len(members), c.group_size, c.allow_plus_one)
    if sizes is None:
        return {"groups": [], "issues": layout_issues([], len(members), c.group_size, c.allow_plus_one)}
    data = await pdata.load(session, branch_id, [c.batch_id], c.start_date - timedelta(days=90),
                            c.start_date - timedelta(days=1))
    tests = data.tests_for_batch(c.batch_id)
    prior = {m.id: pe.aggregate(tests, data.results.get(m.id, {})).metric(c.absent_mode) for m in members}
    rng = random.Random(str(c.id))
    ordered = sorted(members, key=lambda m: (-(prior[m.id] if prior[m.id] is not None else -1), rng.random()))
    filled = snake_fill([m.id for m in ordered], sizes)
    names = rng.sample(NAME_POOL, k=len(filled)) if len(filled) <= len(NAME_POOL) else list(NAME_POOL)
    by_id = {m.id: m for m in members}
    return {
        "based_on_tests": len(tests),
        "groups": [{
            "name": names[i % len(names)], "emoji": EMOJIS[i % len(EMOJIS)], "color": COLORS[i % len(COLORS)],
            "student_ids": g,
            "avg_prior_pct": pe.r1(sum(prior[s] for s in g if prior[s] is not None)
                                   / max(1, sum(1 for s in g if prior[s] is not None)))
            if any(prior[s] is not None for s in g) else None,
            "names": [by_id[s].name for s in g],
        } for i, g in enumerate(filled)],
        "issues": [],
    }


async def lock(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, comp_id: uuid.UUID) -> dict:
    c = await _comp(session, scope, branch_id, comp_id)
    _require_state(c, "DRAFT")
    gs = await _groups_state(session, c)
    if gs["issues"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, " ".join(gs["issues"]))
    c.state, c.locked_at, c.updated_by = "ACTIVE", datetime.now(timezone.utc), scope.user_id
    await session.flush()
    await _audit(session, scope, c, "UPDATE", old={"state": "DRAFT"},
                 new={"state": "ACTIVE", "groups": len(gs["groups"]), "mode": c.absent_mode})
    return await get(session, scope, branch_id, comp_id)


async def unlock(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, comp_id: uuid.UUID) -> dict:
    """Admin only, and only before the first test is counted (PRD §6.6)."""
    scope.require_admin()
    c = await _comp(session, scope, branch_id, comp_id)
    _require_state(c, "ACTIVE")
    data, tests = await _tests(session, c)
    if tests:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Can't unlock: {len(tests)} test(s) already count towards the leaderboard")
    c.state, c.locked_at, c.updated_by = "DRAFT", None, scope.user_id
    await session.flush()
    await _audit(session, scope, c, "UPDATE", old={"state": "ACTIVE"}, new={"state": "DRAFT", "unlocked": True})
    return await get(session, scope, branch_id, comp_id)


async def add_late_joiner(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
                          comp_id: uuid.UUID, group_id: uuid.UUID, student_id: uuid.UUID) -> dict:
    """After lock: a student who joined later goes into a group WITH ROOM; their
    earlier tests are not counted (counts_from = today)."""
    c = await _comp(session, scope, branch_id, comp_id)
    _require_state(c, "ACTIVE")
    batch_now = {s.id for s in (await repo.batch_members(session, branch_id, [c.batch_id])).get(c.batch_id, [])}
    if student_id not in batch_now:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The student must be in this batch")
    rows = await repo.matrix_members(session, c.id, include_deleted=True)
    if any(m.student_id == student_id and not m.is_deleted for m in rows):
        raise HTTPException(status.HTTP_409_CONFLICT, "The student is already in a group")
    groups = {g.id: g for g in await repo.matrix_groups(session, c.id)}
    if group_id not in groups:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found")
    count = sum(1 for m in rows if m.group_id == group_id and not m.is_deleted)
    if count >= c.group_size:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{groups[group_id].name} is full ({count}/{c.group_size})")
    today = await pdata.local_today(session, branch_id)
    prev = next((m for m in rows if m.student_id == student_id), None)
    if prev:
        prev.group_id, prev.is_deleted, prev.counts_from, prev.counts_until = group_id, False, today, None
        prev.updated_by = scope.user_id
    else:
        session.add(MatrixMember(competition_id=c.id, group_id=group_id, student_id=student_id,
                                 counts_from=today, created_by=scope.user_id, updated_by=scope.user_id))
    await session.flush()
    await _audit(session, scope, c, "UPDATE",
                 new={"late_joiner": str(student_id), "group": groups[group_id].name, "counts_from": _iso(today)})
    return await get(session, scope, branch_id, comp_id)


# ── leaderboard ─────────────────────────────────────────────────────────────


async def _tests(session: AsyncSession, c: MatrixCompetition) -> tuple[pdata.PerfData, list[pe.TestMeta]]:
    members = await repo.matrix_members(session, c.id)
    lite = await repo.students_lite(session, c.branch_id, [m.student_id for m in members])
    floor = {sid: s.enrollment_date for sid, s in lite.items()}
    if c.test_rule == "MANUAL":
        ids = [uuid.UUID(t) for t in c.test_ids]
        data = await pdata.load(session, c.branch_id, [c.batch_id], date.min, date.max,
                                test_ids=ids, enrollment_floor=floor)
    else:
        data = await pdata.load(session, c.branch_id, [c.batch_id], c.start_date, c.end_date, enrollment_floor=floor)
    return data, data.tests_for_batch(c.batch_id)


def _window(res: dict, tests: list[pe.TestMeta], start: date | None, until: date | None) -> dict:
    by = {t.id: t for t in tests}
    out = {}
    for tid, r in res.items():
        t = by.get(tid)
        if t is None:
            continue
        if start and t.date and t.date < start:
            continue
        if until and t.date and t.date >= until:
            continue
        out[tid] = r
    return out


def _score_groups(c, groups, members_by_group, results, tests):
    scores, aggs = [], {}
    last = tests[-1] if tests else None
    for g in groups:
        maggs = []
        latest_aggs = []
        for m, res in members_by_group[g.id]:
            a = pe.aggregate(tests, res)
            aggs[m.student_id] = a
            maggs.append(a)
            if last:
                latest_aggs.append(pe.aggregate([last], res))
        latest = pe.group_score(latest_aggs, c.absent_mode, participation_min=0).score if last and latest_aggs else None
        scores.append(pe.group_score(maggs, c.absent_mode, participation_min=c.min_participation_pct,
                                     latest_test_score=latest))
    return scores, aggs


async def leaderboard(session: AsyncSession, c: MatrixCompetition) -> dict:
    data, tests = await _tests(session, c)
    groups = await repo.matrix_groups(session, c.id)
    members = await repo.matrix_members(session, c.id)
    lite = await repo.students_lite(session, c.branch_id, [m.student_id for m in members])

    members_by_group: dict[uuid.UUID, list[tuple[MatrixMember, dict]]] = {g.id: [] for g in groups}
    for m in members:
        s = lite.get(m.student_id)
        until = m.counts_until or (s.left_on if s else None)
        res = _window(data.results.get(m.student_id, {}), tests, m.counts_from, until)
        members_by_group.setdefault(m.group_id, []).append((m, res))

    scores, aggs = _score_groups(c, groups, members_by_group, data.results, tests)
    ranks = pe.rank_groups(scores)
    prev_ranks: list[int | None] = [None] * len(groups)
    if len(tests) >= 2:
        prev = tests[:-1]
        prev_mbg = {gid: [(m, {k: v for k, v in res.items() if k != tests[-1].id}) for m, res in lst]
                    for gid, lst in members_by_group.items()}
        ps, _ = _score_groups(c, groups, prev_mbg, data.results, prev)
        prev_ranks = pe.rank_groups(ps)

    rows = []
    for g, s, rk, pr in zip(groups, scores, ranks, prev_ranks):
        mem = []
        for m, res in sorted(members_by_group[g.id], key=lambda x: (lite[x[0].student_id].name.lower()
                                                                     if x[0].student_id in lite else "")):
            a = aggs[m.student_id]
            st = lite.get(m.student_id)
            cells = []
            for t in tests:
                r = res.get(t.id)
                if r is None:
                    cells.append({"state": "NA"})
                elif not r.attended:
                    cells.append({"state": "AB"})
                else:
                    cells.append({"state": "OK", "marks": r.marks})
            mem.append({
                "student_id": m.student_id, "name": st.name if st else "—", "roll": st.roll if st else None,
                "attended": a.attended, "conducted": a.conducted,
                "total": pe.r2(a.total(c.absent_mode)), "pct": pe.r2(a.metric(c.absent_mode)),
                "counts_from": m.counts_from, "left_on": m.counts_until or (st.left_on if st else None),
                "cells": cells,
            })
        per_test = []
        for i, t in enumerate(tests):
            ms = [(mm, res) for mm, res in members_by_group[g.id]]
            ta = [pe.aggregate([t], res) for _, res in ms]
            per_test.append(pe.r2(pe.group_score(ta, c.absent_mode, participation_min=0).score) if ta else None)
        progress = []
        for i in range(len(tests)):
            cum = [pe.aggregate(tests[: i + 1], res) for _, res in members_by_group[g.id]]
            progress.append(pe.r2(pe.group_score(cum, c.absent_mode, participation_min=0).score) if cum else None)
        rows.append({
            "group_id": g.id, "name": g.name, "emoji": g.emoji, "color": g.color,
            "rank": rk, "previous_rank": pr,
            "movement": (pr - rk) if (rk is not None and pr is not None) else None,
            "score": pe.r2(s.score), "pct_of_max": pe.r2(s.pct_of_max),
            "total_marks": pe.r2(s.total_marks), "max_possible": pe.r2(s.max_possible),
            "attended_slots": s.attended_slots, "total_slots": s.total_slots,
            "participation_pct": pe.r1(s.participation_pct),
            "eligible": s.eligible, "reason": s.reason,
            "members": mem, "per_test": per_test, "progress": progress,
        })
    rows.sort(key=lambda r: (r["rank"] is None, r["rank"] or 0, -(r["score"] or 0), r["name"].lower()))
    return {
        "mode": c.absent_mode, "mode_label": pe.MODE_LABELS[c.absent_mode], "formula": FORMULA[c.absent_mode],
        "participation_min": c.min_participation_pct if c.absent_mode == "B" else None,
        "tests": [{"test_id": t.id, "name": t.name, "date": t.date, "max_marks": t.max_marks} for t in tests],
        "excluded_tests": [{"name": v.meta.name, "date": v.meta.date, "reason": v.void_reason}
                           for v in data.tests if v.void],
        "rows": rows,
        "winners": [r["group_id"] for r in rows if r["rank"] == 1],
        "computed_at": datetime.now(timezone.utc),
    }


def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_jsonable(v) for v in x]
    if isinstance(x, uuid.UUID):
        return str(x)
    if isinstance(x, (date, datetime)):
        return x.isoformat()
    return x


async def close(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, comp_id: uuid.UUID) -> dict:
    """Freeze the final leaderboard and declare the winner(s) — joint winners
    when still tied after every tie-breaker."""
    c = await _comp(session, scope, branch_id, comp_id)
    _require_state(c, "ACTIVE")
    await _finalize(session, c, scope.user_id, auto=False)
    return await get(session, scope, branch_id, comp_id)


async def _finalize(session: AsyncSession, c: MatrixCompetition, actor: uuid.UUID | None, *, auto: bool) -> list[dict]:
    """Freeze the leaderboard and declare winner(s). ``actor`` None = automatic close."""
    lb = await leaderboard(session, c)
    winners = [r for r in lb["rows"] if r["rank"] == 1]
    c.result = _jsonable({**lb, "winner_groups": [{
        "group_id": r["group_id"], "name": r["name"], "emoji": r["emoji"], "color": r["color"],
        "score": r["score"], "pct_of_max": r["pct_of_max"],
        "members": [{"name": m["name"], "roll": m["roll"]} for m in r["members"]],
    } for r in winners], "declared_at": datetime.now(timezone.utc), "auto_closed": auto})
    c.state, c.closed_at, c.closed_by, c.updated_by = "CLOSED", datetime.now(timezone.utc), actor, actor
    await session.flush()
    await audit_service.log_action(
        session, user_id=actor, action="UPDATE", table_name="matrix_competitions", record_id=c.id,
        old_values={"state": "ACTIVE"},
        new_values={"state": "CLOSED", "auto": auto, "winners": [r["name"] for r in winners]}, branch_id=c.branch_id,
    )
    return winners


def auto_close_on(c: MatrixCompetition, days: int) -> date | None:
    """The day an ACTIVE competition closes by itself (None = manual only)."""
    return c.end_date + timedelta(days=days + 1) if days > 0 else None


async def _recipients(c: MatrixCompetition) -> list[uuid.UUID]:
    return [u for u in dict.fromkeys([c.teacher_user_id, c.created_by]) if u]


async def month_end_sweep(session: AsyncSession, today_for: Callable[[uuid.UUID], date]) -> dict:
    """Hourly: remind once when the competition period ends, and close
    competitions whose grace period has passed (``matrix_auto_close_days``;
    0 = the admin closes by hand). ``today_for(branch_id)`` gives the branch's
    local date."""
    reminded = closed = 0
    days_by_branch: dict[uuid.UUID, int] = {}
    batch_names: dict[uuid.UUID, str] = {}
    for c in await repo.active_competitions(session):
        if c.branch_id not in days_by_branch:
            days_by_branch[c.branch_id] = (await pol.resolve(session, c.branch_id)).matrix_auto_close_days
        days = days_by_branch[c.branch_id]
        today = today_for(c.branch_id)
        if today < c.end_date:
            continue
        if c.batch_id not in batch_names:
            batch_names.update(dict(await repo.batches(session, c.branch_id, [c.batch_id])))
        label = f"MATRIX {batch_names.get(c.batch_id, '')} · {c.month.strftime('%B %Y')}"
        due = auto_close_on(c, days)
        if due is not None and today >= due:
            winners = await _finalize(session, c, None, auto=True)
            msg = (f"{label} closed automatically — winner: {' & '.join(w['name'] for w in winners)}"
                   if winners else f"{label} closed automatically — no group met the rules")
            for u in await _recipients(c):
                await notify(session, branch_id=c.branch_id, user_id=u, record_type="matrix", record_id=c.id, message=msg)
            closed += 1
        elif c.reminded_at is None:
            msg = (f"{label} has ended. It closes automatically on {due.strftime('%d %b')} — add any late test before then."
                   if due else f"{label} has ended — close it to declare the winner.")
            for u in await _recipients(c):
                await notify(session, branch_id=c.branch_id, user_id=u, record_type="matrix", record_id=c.id, message=msg)
            c.reminded_at = datetime.now(timezone.utc)
            reminded += 1
    await session.flush()
    return {"reminded": reminded, "closed": closed}


async def reopen(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, comp_id: uuid.UUID,
                 reason: str) -> dict:
    scope.require_admin()
    c = await _comp(session, scope, branch_id, comp_id)
    _require_state(c, "CLOSED")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give a reason for reopening (5+ characters)")
    old_w = [w["name"] for w in (c.result or {}).get("winner_groups", [])]
    c.state, c.result, c.closed_at, c.closed_by, c.updated_by = "ACTIVE", None, None, None, scope.user_id
    c.reminded_at = None
    await session.flush()
    await _audit(session, scope, c, "UPDATE", old={"state": "CLOSED", "winners": old_w},
                 new={"state": "ACTIVE", "reopened": True, "reason": reason[:500]})
    return await get(session, scope, branch_id, comp_id)


# ── read ────────────────────────────────────────────────────────────────────


def _summary(c: MatrixCompetition, batch_names: dict, names: dict) -> dict:
    res = c.result or {}
    return {
        "id": c.id, "name": c.name, "batch_id": c.batch_id, "batch_name": batch_names.get(c.batch_id, "—"),
        "month": c.month, "state": c.state, "group_size": c.group_size, "allow_plus_one": c.allow_plus_one,
        "absent_mode": c.absent_mode, "mode_label": pe.MODE_LABELS[c.absent_mode], "mode_source": c.mode_source,
        "min_participation_pct": c.min_participation_pct, "test_rule": c.test_rule, "test_ids": c.test_ids,
        "start_date": c.start_date, "end_date": c.end_date,
        "teacher_user_id": c.teacher_user_id, "teacher_name": names.get(c.teacher_user_id) if c.teacher_user_id else None,
        "locked_at": c.locked_at, "closed_at": c.closed_at,
        "winners": res.get("winner_groups", []),
    }


async def list_competitions(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID,
                            batch_id: uuid.UUID | None = None) -> list[dict]:
    if batch_id is not None:
        scope.require_batch(batch_id)
    rows = await repo.matrix_competitions(session, branch_id, scope.filter(), batch_id=batch_id)
    batch_names = dict(await repo.batches(session, branch_id, list({r.batch_id for r in rows})))
    names = await repo.user_names(session, [r.teacher_user_id for r in rows])
    return [_summary(r, batch_names, names) for r in rows]


async def get(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, comp_id: uuid.UUID) -> dict:
    c = await _comp(session, scope, branch_id, comp_id)
    batch_names = dict(await repo.batches(session, branch_id, [c.batch_id]))
    names = await repo.user_names(session, [c.teacher_user_id, c.closed_by])
    out = {
        **_summary(c, batch_names, names),
        **await _groups_state(session, c),
        "closed_by_name": names.get(c.closed_by) if c.closed_by else None,
        "auto_closed": bool((c.result or {}).get("auto_closed")),
        "auto_close_on": (auto_close_on(c, (await pol.resolve(session, branch_id)).matrix_auto_close_days)
                          if c.state == "ACTIVE" else None),
        "can_admin": scope.is_admin,
        "can_edit_groups": c.state == "DRAFT",
    }
    out["leaderboard"] = c.result if c.state == "CLOSED" else await leaderboard(session, c)
    return out


async def share_targets(session: AsyncSession, scope: pol.PerfScope, branch_id: uuid.UUID, batch_id: uuid.UUID) -> list[dict]:
    scope.require_admin()
    return [{"user_id": u, "name": n} for u, n in await repo.batch_teacher_users(session, batch_id)]
