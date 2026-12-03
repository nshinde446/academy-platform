"""Load performance facts once and turn them into engine inputs.

Shared by every Performance product (analytics, compiled rank list, PTM,
MATRIX) so they all see the same tests, the same void-test exclusions and the
same results.
"""

from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.repositories import performance_repository as repo
from app.modules.analytics.services import performance_engine as pe
from app.modules.attendance.services.daily_service import branch_timezone
from app.modules.attendance.time_utils import day_bounds, get_tz, local_date_of


@dataclass
class TestView:
    meta: pe.TestMeta
    batch_ids: frozenset[uuid.UUID]
    result_count: int
    attended_count: int
    void_reason: str | None   # set = excluded from every calculation
    fingerprint: str

    @property
    def void(self) -> bool:
        return self.void_reason is not None


@dataclass
class PerfData:
    start: date
    end: date
    tests: list[TestView]                                   # all, chronological
    results: dict[uuid.UUID, dict[uuid.UUID, pe.Result]]    # student -> test -> result (valid tests only)
    warnings: list[dict] = field(default_factory=list)

    @property
    def valid_tests(self) -> list[pe.TestMeta]:
        return [t.meta for t in self.tests if not t.void]

    def tests_for_batch(self, batch_id: uuid.UUID) -> list[pe.TestMeta]:
        return [t.meta for t in self.tests if not t.void and batch_id in t.batch_ids]

    def test(self, test_id: uuid.UUID) -> TestView | None:
        return next((t for t in self.tests if t.meta.id == test_id), None)

    def fingerprints(self) -> dict[str, str]:
        return {str(t.meta.id): t.fingerprint for t in self.tests}


async def local_today(session: AsyncSession, branch_id: uuid.UUID) -> date:
    return datetime.now(get_tz(await branch_timezone(session, branch_id))).date()


def default_period(today: date, months: int = 3) -> tuple[date, date]:
    return today - timedelta(days=round(months * 30.44)), today


def _fingerprint(test: repo.TestRow, marks: list) -> str:
    """Content fingerprint of a test's results: changes on any re-upload, edit
    or deletion, so 'data changed' banners are computed, never stored."""
    h = hashlib.sha1()
    h.update(f"{test.total_marks}|{test.updated_at}".encode())
    for m in sorted(marks, key=lambda m: str(m.student_id)):
        h.update(f"{m.student_id}:{int(bool(m.is_absent))}:{m.marks_obtained}:{m.updated_at}".encode())
    return h.hexdigest()[:16]


async def load(
    session: AsyncSession,
    branch_id: uuid.UUID,
    batch_ids: list[uuid.UUID] | None,
    start: date,
    end: date,
    *,
    test_ids: list[uuid.UUID] | None = None,
    enrollment_floor: dict[uuid.UUID, date | None] | None = None,
) -> PerfData:
    """Tests of ``batch_ids`` scheduled in [start, end] (local dates) — or
    exactly ``test_ids`` — with every student's results.

    A test where nobody attended is VOID (almost always "results not uploaded
    yet"): it is listed as a warning and excluded everywhere. A past test with
    no result rows at all is also listed ("no results uploaded")."""
    tz = await branch_timezone(session, branch_id)
    if test_ids is not None:
        rows = [t for t in await repo.tests_for_batches(session, branch_id, batch_ids) if t.id in set(test_ids)]
    else:
        rows = await repo.tests_for_batches(
            session, branch_id, batch_ids, day_bounds(start, tz)[0], day_bounds(end, tz)[1]
        )
    ids = [t.id for t in rows]
    marks = await repo.marks(session, ids)
    layout = await repo.subject_layout(session, ids)
    smarks = await repo.subject_marks(session, ids)

    by_test: dict[uuid.UUID, list] = defaultdict(list)
    for m in marks:
        by_test[m.test_id].append(m)

    today = datetime.now(get_tz(tz)).date()
    views: list[TestView] = []
    warnings: list[dict] = []
    for t in rows:
        d = local_date_of(t.scheduled_at, tz) if t.scheduled_at else None
        ms = by_test.get(t.id, [])
        attended = sum(1 for m in ms if not m.is_absent)
        reason = None
        if not ms:
            reason = "No results uploaded yet"
        elif attended == 0:
            reason = "Everyone is marked absent — results were probably not uploaded"
        meta = pe.TestMeta(t.id, t.name, d, t.total_marks, dict(layout.get(t.id, {})))
        v = TestView(meta, t.batch_ids, len(ms), attended, reason, _fingerprint(t, ms))
        views.append(v)
        if reason and (d is None or d <= today):
            warnings.append({
                "test_id": t.id, "test_name": t.name, "date": d,
                "reason": reason, "rows": len(ms),
            })
    views.sort(key=lambda v: (v.meta.date or date.min, v.meta.name))

    valid = {v.meta.id for v in views if not v.void}
    results: dict[uuid.UUID, dict[uuid.UUID, pe.Result]] = defaultdict(dict)
    meta_by_id = {v.meta.id: v.meta for v in views}
    floor = enrollment_floor or {}
    for m in marks:
        if m.test_id not in valid:
            continue
        att = not m.is_absent
        tdate = meta_by_id[m.test_id].date
        joined = floor.get(m.student_id)
        if not att and joined and tdate and tdate < joined:
            continue  # absent before they joined: not conducted for them
        results[m.student_id][m.test_id] = pe.Result(
            m.test_id, att, float(m.marks_obtained) if att else None,
            dict(smarks.get((m.test_id, m.student_id), {})),
        )
    return PerfData(start, end, views, results, warnings)
