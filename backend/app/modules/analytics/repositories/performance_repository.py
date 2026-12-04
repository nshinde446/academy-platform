"""Data access for the Academic Performance suite.

Bulk loaders only: each request loads its facts in a handful of queries and
hands plain values to ``performance_engine``. Every query is branch-scoped and
filters soft-deleted rows (docs/db_conventions.md).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic.models.academic_models import Subject
from app.modules.analytics.models.analytics_models import (
    CompiledRankList,
    MatrixCompetition,
    MatrixGroup,
    MatrixMember,
    PerfJob,
    PerformancePolicy,
    PtmReport,
    PtmRequest,
)
from app.modules.attendance.models.attendance_models import DailyAttendance
from app.modules.auth.models.auth_models import Role, User, UserBranchRole, UserRole
from app.modules.batch.models.batch_models import Batch
from app.modules.student.models.student_models import Student, StudentBatchMapping
from app.modules.teacher.models.teacher_models import (
    Teacher,
    TeacherBatchMapping,
    TeacherBatchSubjectMapping,
)
from app.modules.tests.models.test_models import (
    StudentMark,
    Test,
    TestBatch,
    TestSubject,
    TestSubjectMark,
)


def canonical_subject(name: str | None) -> str:
    """Subject rows are duplicated per course (CLAUDE.md landmine) and spelled
    inconsistently; analytics groups by a normalised NAME, never by id."""
    return " ".join((name or "—").split()).title()


@dataclass(frozen=True)
class StudentRow:
    id: uuid.UUID
    name: str
    roll: str | None
    enrollment_date: date | None
    cancelled: bool


@dataclass(frozen=True)
class TestRow:
    id: uuid.UUID
    name: str
    scheduled_at: datetime | None
    total_marks: float
    batch_ids: frozenset[uuid.UUID]
    updated_at: datetime | None


# ── batches & scope ──────────────────────────────────────────────────────────


async def batches(
    session: AsyncSession, branch_id: uuid.UUID, batch_ids: list[uuid.UUID] | None = None
) -> list[tuple[uuid.UUID, str]]:
    q = select(Batch.id, Batch.name).where(
        Batch.branch_id == branch_id, Batch.is_deleted == False,  # noqa: E712
    )
    if batch_ids is not None:
        if not batch_ids:
            return []
        q = q.where(Batch.id.in_(batch_ids))
    return [(i, n) for i, n in (await session.execute(q.order_by(Batch.name))).all()]


async def teacher_batch_ids(session: AsyncSession, user_id: uuid.UUID) -> set[uuid.UUID]:
    """Batches assigned to the teacher linked to this login (batch mapping ∪
    batch-subject mapping)."""
    tids = [r[0] for r in (await session.execute(
        select(Teacher.id).where(Teacher.user_id == user_id, Teacher.is_deleted == False)  # noqa: E712
    )).all()]
    if not tids:
        return set()
    a = (await session.execute(
        select(TeacherBatchMapping.batch_id).where(
            TeacherBatchMapping.teacher_id.in_(tids),
            TeacherBatchMapping.is_deleted == False,  # noqa: E712
        )
    )).all()
    b = (await session.execute(
        select(TeacherBatchSubjectMapping.batch_id).where(
            TeacherBatchSubjectMapping.teacher_id.in_(tids),
            TeacherBatchSubjectMapping.is_deleted == False,  # noqa: E712
        )
    )).all()
    return {r[0] for r in a} | {r[0] for r in b}


# ── students ────────────────────────────────────────────────────────────────


def _student_row(s: Student) -> StudentRow:
    return StudentRow(
        id=s.id,
        name=f"{s.first_name or ''} {s.last_name or ''}".strip() or "—",
        roll=s.enrollment_number,
        enrollment_date=s.enrollment_date,
        cancelled=s.cancelled_at is not None,
    )


async def batch_members(
    session: AsyncSession, branch_id: uuid.UUID, batch_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[StudentRow]]:
    """Current, non-cancelled members per batch."""
    out: dict[uuid.UUID, list[StudentRow]] = defaultdict(list)
    if not batch_ids:
        return out
    rows = (await session.execute(
        select(StudentBatchMapping.batch_id, Student)
        .join(Student, Student.id == StudentBatchMapping.student_id)
        .where(
            StudentBatchMapping.batch_id.in_(batch_ids),
            StudentBatchMapping.branch_id == branch_id,
            StudentBatchMapping.is_deleted == False,  # noqa: E712
            Student.is_deleted == False,  # noqa: E712
            Student.cancelled_at.is_(None),
        )
    )).all()
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for bid, s in rows:
        if (bid, s.id) in seen:
            continue
        seen.add((bid, s.id))
        out[bid].append(_student_row(s))
    for bid in out:
        out[bid].sort(key=lambda r: r.name.lower())
    return out


async def student(session: AsyncSession, branch_id: uuid.UUID, student_id: uuid.UUID) -> StudentRow | None:
    s = (await session.execute(
        select(Student).where(
            Student.id == student_id, Student.branch_id == branch_id,
            Student.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()
    return _student_row(s) if s else None


async def student_batch_ids(session: AsyncSession, student_id: uuid.UUID) -> list[uuid.UUID]:
    return [r[0] for r in (await session.execute(
        select(StudentBatchMapping.batch_id).where(
            StudentBatchMapping.student_id == student_id,
            StudentBatchMapping.is_deleted == False,  # noqa: E712
        )
    )).all()]


async def search_students(
    session: AsyncSession, branch_id: uuid.UUID, q: str,
    batch_ids: list[uuid.UUID] | None, limit: int = 20,
) -> list[tuple[StudentRow, uuid.UUID, str]]:
    """(student, batch_id, batch_name) matches on name or roll number."""
    like = f"%{q.strip().lower()}%"
    stmt = (
        select(Student, Batch.id, Batch.name)
        .join(StudentBatchMapping, StudentBatchMapping.student_id == Student.id)
        .join(Batch, Batch.id == StudentBatchMapping.batch_id)
        .where(
            Student.branch_id == branch_id,
            Student.is_deleted == False,  # noqa: E712
            StudentBatchMapping.is_deleted == False,  # noqa: E712
            Batch.is_deleted == False,  # noqa: E712
            or_(
                func.lower(Student.first_name + " " + Student.last_name).like(like),
                func.lower(func.coalesce(Student.enrollment_number, "")).like(like),
            ),
        )
        .order_by(Student.first_name, Student.last_name)
        .limit(limit)
    )
    if batch_ids is not None:
        if not batch_ids:
            return []
        stmt = stmt.where(StudentBatchMapping.batch_id.in_(batch_ids))
    return [(_student_row(s), bid, bname) for s, bid, bname in (await session.execute(stmt)).all()]


# ── tests & results ─────────────────────────────────────────────────────────


async def tests_for_batches(
    session: AsyncSession, branch_id: uuid.UUID, batch_ids: list[uuid.UUID] | None,
    start: datetime | None = None, end: datetime | None = None,
) -> list[TestRow]:
    """Tests linked to any of ``batch_ids`` (primary batch or multi-batch link)
    in [start, end). ``batch_ids=None`` = every batch in the branch."""
    q = select(Test).where(Test.branch_id == branch_id, Test.is_deleted == False)  # noqa: E712
    if start is not None:
        q = q.where(Test.scheduled_at >= start)
    if end is not None:
        q = q.where(Test.scheduled_at < end)
    tests = list((await session.execute(q)).scalars().all())
    if not tests:
        return []
    links: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for tid, bid in (await session.execute(
        select(TestBatch.test_id, TestBatch.batch_id).where(
            TestBatch.test_id.in_([t.id for t in tests]),
            TestBatch.is_deleted == False,  # noqa: E712
        )
    )).all():
        links[tid].add(bid)
    wanted = None if batch_ids is None else set(batch_ids)
    out: list[TestRow] = []
    for t in tests:
        bids = frozenset({t.batch_id} | links.get(t.id, set()))
        if wanted is not None and not (bids & wanted):
            continue
        out.append(TestRow(t.id, t.name, t.scheduled_at, float(t.total_marks or 0.0), bids, t.updated_at))
    return out


async def marks(session: AsyncSession, test_ids: list[uuid.UUID]) -> list[StudentMark]:
    if not test_ids:
        return []
    return list((await session.execute(
        select(StudentMark).where(
            StudentMark.test_id.in_(test_ids), StudentMark.is_deleted == False,  # noqa: E712
        )
    )).scalars().all())


async def subject_layout(
    session: AsyncSession, test_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, float]]:
    """test_id -> {canonical subject name: section max}. Only tests created with
    per-subject totals have a layout (others are skipped by subject analysis)."""
    out: dict[uuid.UUID, dict[str, float]] = defaultdict(dict)
    if not test_ids:
        return out
    for tid, name, total in (await session.execute(
        select(TestSubject.test_id, Subject.name, TestSubject.total_marks)
        .join(Subject, Subject.id == TestSubject.subject_id)
        .where(
            TestSubject.test_id.in_(test_ids),
            TestSubject.is_deleted == False,  # noqa: E712
            TestSubject.total_marks.is_not(None),
        )
    )).all():
        out[tid][canonical_subject(name)] = float(total)
    return out


async def subject_marks(
    session: AsyncSession, test_ids: list[uuid.UUID]
) -> dict[tuple[uuid.UUID, uuid.UUID], dict[str, float | None]]:
    """(test_id, student_id) -> {subject: marks | None(absent)}."""
    out: dict[tuple[uuid.UUID, uuid.UUID], dict[str, float | None]] = defaultdict(dict)
    if not test_ids:
        return out
    for tid, sid, name, m, absent in (await session.execute(
        select(
            TestSubjectMark.test_id, TestSubjectMark.student_id, Subject.name,
            TestSubjectMark.marks_obtained, TestSubjectMark.absent,
        )
        .join(Subject, Subject.id == TestSubjectMark.subject_id)
        .where(
            TestSubjectMark.test_id.in_(test_ids),
            TestSubjectMark.is_deleted == False,  # noqa: E712
        )
    )).all():
        out[(tid, sid)][canonical_subject(name)] = None if absent else m
    return out


# ── class attendance ────────────────────────────────────────────────────────


async def daily_attendance(
    session: AsyncSession, branch_id: uuid.UUID, student_ids: list[uuid.UUID],
    start: date, end: date,
) -> dict[uuid.UUID, dict[date, bool]]:
    """student -> {day: present?} from the biometric day ledger (PRESENT/LATE =
    present) for start <= day <= end."""
    out: dict[uuid.UUID, dict[date, bool]] = defaultdict(dict)
    if not student_ids:
        return out
    for sid, d, st in (await session.execute(
        select(DailyAttendance.student_id, DailyAttendance.attendance_date, DailyAttendance.day_status)
        .where(
            DailyAttendance.branch_id == branch_id,
            DailyAttendance.student_id.in_(student_ids),
            DailyAttendance.attendance_date >= start,
            DailyAttendance.attendance_date <= end,
            DailyAttendance.is_deleted == False,  # noqa: E712
        )
    )).all():
        out[sid][d] = st in ("PRESENT", "LATE")
    return out


# ── policy ──────────────────────────────────────────────────────────────────


async def policies(session: AsyncSession, branch_id: uuid.UUID) -> list[PerformancePolicy]:
    return list((await session.execute(
        select(PerformancePolicy).where(
            PerformancePolicy.branch_id == branch_id,
            PerformancePolicy.is_deleted == False,  # noqa: E712
        ).order_by(PerformancePolicy.created_at)
    )).scalars().all())


async def policy_row(
    session: AsyncSession, branch_id: uuid.UUID, batch_id: uuid.UUID | None
) -> PerformancePolicy | None:
    q = select(PerformancePolicy).where(
        PerformancePolicy.branch_id == branch_id,
        PerformancePolicy.is_deleted == False,  # noqa: E712
    )
    q = q.where(PerformancePolicy.batch_id.is_(None) if batch_id is None else PerformancePolicy.batch_id == batch_id)
    return (await session.execute(q.order_by(PerformancePolicy.created_at))).scalars().first()


# ── compiled rank lists ─────────────────────────────────────────────────────


async def compiled_lists(
    session: AsyncSession, branch_id: uuid.UUID, batch_ids: list[uuid.UUID] | None,
    batch_id: uuid.UUID | None = None,
) -> list[CompiledRankList]:
    q = select(CompiledRankList).where(
        CompiledRankList.branch_id == branch_id,
        CompiledRankList.is_deleted == False,  # noqa: E712
    )
    if batch_ids is not None:
        if not batch_ids:
            return []
        q = q.where(CompiledRankList.batch_id.in_(batch_ids))
    if batch_id is not None:
        q = q.where(CompiledRankList.batch_id == batch_id)
    return list((await session.execute(q.order_by(CompiledRankList.created_at.desc()))).scalars().all())


async def compiled_list(session: AsyncSession, branch_id: uuid.UUID, list_id: uuid.UUID) -> CompiledRankList | None:
    return (await session.execute(
        select(CompiledRankList).where(
            CompiledRankList.id == list_id,
            CompiledRankList.branch_id == branch_id,
            CompiledRankList.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()


async def user_names(session: AsyncSession, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = [u for u in set(user_ids) if u]
    if not ids:
        return {}
    return {
        uid: f"{fn or ''} {ln or ''}".strip() or "—"
        for uid, fn, ln in (await session.execute(
            select(User.id, User.first_name, User.last_name).where(User.id.in_(ids))
        )).all()
    }


# ── PTM reports ─────────────────────────────────────────────────────────────


async def ptm_reports(
    session: AsyncSession, branch_id: uuid.UUID, batch_ids: list[uuid.UUID] | None,
    *, batch_id: uuid.UUID | None = None, student_id: uuid.UUID | None = None,
    shared_with: uuid.UUID | None = None, limit: int = 500,
) -> list[PtmReport]:
    q = select(PtmReport).where(PtmReport.branch_id == branch_id, PtmReport.is_deleted == False)  # noqa: E712
    if batch_ids is not None:
        if not batch_ids:
            return []
        q = q.where(PtmReport.batch_id.in_(batch_ids))
    if batch_id is not None:
        q = q.where(PtmReport.batch_id == batch_id)
    if student_id is not None:
        q = q.where(PtmReport.student_id == student_id)
    if shared_with is not None:
        q = q.where(PtmReport.shared_with == shared_with)
    return list((await session.execute(q.order_by(PtmReport.generated_at.desc()).limit(limit))).scalars().all())


async def ptm_report(session: AsyncSession, branch_id: uuid.UUID, report_id: uuid.UUID) -> PtmReport | None:
    return (await session.execute(
        select(PtmReport).where(
            PtmReport.id == report_id, PtmReport.branch_id == branch_id,
            PtmReport.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()


async def batch_teacher_users(session: AsyncSession, batch_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    """Logins of teachers assigned to a batch — the people a report can be shared with."""
    a = select(TeacherBatchMapping.teacher_id).where(
        TeacherBatchMapping.batch_id == batch_id, TeacherBatchMapping.is_deleted == False  # noqa: E712
    )
    b = select(TeacherBatchSubjectMapping.teacher_id).where(
        TeacherBatchSubjectMapping.batch_id == batch_id, TeacherBatchSubjectMapping.is_deleted == False  # noqa: E712
    )
    rows = (await session.execute(
        select(User.id, User.first_name, User.last_name)
        .join(Teacher, Teacher.user_id == User.id)
        .where(Teacher.is_deleted == False, or_(Teacher.id.in_(a), Teacher.id.in_(b)))  # noqa: E712
        .distinct()
    )).all()
    return sorted(((uid, f"{fn or ''} {ln or ''}".strip() or "—") for uid, fn, ln in rows), key=lambda x: x[1])


# ── MATRIX competitions ─────────────────────────────────────────────────────


async def matrix_competitions(
    session: AsyncSession, branch_id: uuid.UUID, batch_ids: list[uuid.UUID] | None,
    *, batch_id: uuid.UUID | None = None,
) -> list[MatrixCompetition]:
    q = select(MatrixCompetition).where(
        MatrixCompetition.branch_id == branch_id, MatrixCompetition.is_deleted == False  # noqa: E712
    )
    if batch_ids is not None:
        if not batch_ids:
            return []
        q = q.where(MatrixCompetition.batch_id.in_(batch_ids))
    if batch_id is not None:
        q = q.where(MatrixCompetition.batch_id == batch_id)
    return list((await session.execute(
        q.order_by(MatrixCompetition.month.desc(), MatrixCompetition.created_at.desc())
    )).scalars().all())


async def matrix_competition(session: AsyncSession, branch_id: uuid.UUID, comp_id: uuid.UUID) -> MatrixCompetition | None:
    return (await session.execute(
        select(MatrixCompetition).where(
            MatrixCompetition.id == comp_id, MatrixCompetition.branch_id == branch_id,
            MatrixCompetition.is_deleted == False,  # noqa: E712
        )
    )).scalar_one_or_none()


async def matrix_competition_for_month(
    session: AsyncSession, branch_id: uuid.UUID, batch_id: uuid.UUID, month: date,
) -> MatrixCompetition | None:
    return (await session.execute(
        select(MatrixCompetition).where(
            MatrixCompetition.branch_id == branch_id, MatrixCompetition.batch_id == batch_id,
            MatrixCompetition.month == month, MatrixCompetition.is_deleted == False,  # noqa: E712
        )
    )).scalars().first()


async def matrix_groups(session: AsyncSession, comp_id: uuid.UUID) -> list[MatrixGroup]:
    return list((await session.execute(
        select(MatrixGroup).where(MatrixGroup.competition_id == comp_id, MatrixGroup.is_deleted == False)  # noqa: E712
        .order_by(MatrixGroup.position, MatrixGroup.created_at)
    )).scalars().all())


async def matrix_members(session: AsyncSession, comp_id: uuid.UUID, *, include_deleted: bool = False) -> list[MatrixMember]:
    q = select(MatrixMember).where(MatrixMember.competition_id == comp_id)
    if not include_deleted:
        q = q.where(MatrixMember.is_deleted == False)  # noqa: E712
    return list((await session.execute(q)).scalars().all())


@dataclass
class StudentLite:
    id: uuid.UUID
    name: str
    roll: str | None
    enrollment_date: date | None
    left_on: date | None


async def students_lite(session: AsyncSession, branch_id: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, StudentLite]:
    """Students by id INCLUDING cancelled ones (a leaver stays in their group)."""
    if not ids:
        return {}
    out = {}
    for s in (await session.execute(
        select(Student).where(Student.id.in_(list(set(ids))), Student.branch_id == branch_id)
    )).scalars().all():
        out[s.id] = StudentLite(
            id=s.id, name=f"{s.first_name or ''} {s.last_name or ''}".strip() or "—",
            roll=s.enrollment_number, enrollment_date=s.enrollment_date,
            left_on=s.cancelled_at,
        )
    return out


# ── workflow: admins, PTM requests, jobs, MATRIX housekeeping ────────────────


async def admin_user_ids(session: AsyncSession, branch_id: uuid.UUID, roles: frozenset[str]) -> list[uuid.UUID]:
    """Active users holding an admin role, globally or for this branch — the
    people notified about teacher PTM requests."""
    glob = (
        select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
        .where(Role.name.in_(roles), UserRole.is_deleted == False)  # noqa: E712
    )
    local = (
        select(UserBranchRole.user_id).join(Role, Role.id == UserBranchRole.role_id)
        .where(Role.name.in_(roles), UserBranchRole.branch_id == branch_id,
               UserBranchRole.is_deleted == False)  # noqa: E712
    )
    rows = (await session.execute(
        select(User.id).where(
            User.is_deleted == False, User.status == "active",  # noqa: E712
            or_(User.id.in_(glob), User.id.in_(local)),
        )
    )).scalars().all()
    return sorted(set(rows), key=str)


async def ptm_requests(
    session: AsyncSession, branch_id: uuid.UUID, *, requested_by: uuid.UUID | None = None,
    state: str | None = None, limit: int = 200,
) -> list[PtmRequest]:
    q = select(PtmRequest).where(PtmRequest.branch_id == branch_id, PtmRequest.is_deleted == False)  # noqa: E712
    if requested_by is not None:
        q = q.where(PtmRequest.requested_by == requested_by)
    if state is not None:
        q = q.where(PtmRequest.state == state)
    return list((await session.execute(q.order_by(PtmRequest.created_at.desc()).limit(limit))).scalars().all())


async def ptm_request(session: AsyncSession, branch_id: uuid.UUID, request_id: uuid.UUID) -> PtmRequest | None:
    return (await session.execute(
        select(PtmRequest).where(PtmRequest.id == request_id, PtmRequest.branch_id == branch_id,
                                 PtmRequest.is_deleted == False)  # noqa: E712
    )).scalar_one_or_none()


async def perf_job(session: AsyncSession, job_id: uuid.UUID, branch_id: uuid.UUID | None = None) -> PerfJob | None:
    q = select(PerfJob).where(PerfJob.id == job_id, PerfJob.is_deleted == False)  # noqa: E712
    if branch_id is not None:
        q = q.where(PerfJob.branch_id == branch_id)
    return (await session.execute(q)).scalar_one_or_none()


async def perf_jobs(session: AsyncSession, branch_id: uuid.UUID, *, created_by: uuid.UUID | None = None,
                    limit: int = 20) -> list[PerfJob]:
    q = select(PerfJob).where(PerfJob.branch_id == branch_id, PerfJob.is_deleted == False)  # noqa: E712
    if created_by is not None:
        q = q.where(PerfJob.created_by == created_by)
    return list((await session.execute(q.order_by(PerfJob.created_at.desc()).limit(limit))).scalars().all())


async def perf_jobs_in_state(session: AsyncSession, states: tuple[str, ...]) -> list[PerfJob]:
    return list((await session.execute(
        select(PerfJob).where(PerfJob.state.in_(states), PerfJob.is_deleted == False)  # noqa: E712
    )).scalars().all())


async def active_competitions(session: AsyncSession) -> list[MatrixCompetition]:
    """Every ACTIVE competition in every branch (auto-close / reminder sweep)."""
    return list((await session.execute(
        select(MatrixCompetition).where(MatrixCompetition.state == "ACTIVE",
                                        MatrixCompetition.is_deleted == False)  # noqa: E712
    )).scalars().all())
