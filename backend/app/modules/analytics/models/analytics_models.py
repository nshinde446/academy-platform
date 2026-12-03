import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database.base import BaseModel


class AnalyticsStudentSummary(BaseModel):
    __tablename__ = "analytics_student_summary"

    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("students.id"), nullable=False
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )
    academic_year_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("academic_years.id"), nullable=False
    )
    total_attendance: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    present_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    absent_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    late_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attendance_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    average_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    weak_topics: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class AnalyticsTeacherSummary(BaseModel):
    __tablename__ = "analytics_teacher_summary"

    teacher_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("teachers.id"), nullable=False
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )
    academic_year_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("academic_years.id"), nullable=False
    )
    total_lectures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_lectures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_delay_minutes: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_student_attendance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class AnalyticsBatchSummary(BaseModel):
    __tablename__ = "analytics_batch_summary"

    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("batches.id"), nullable=False
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )
    academic_year_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("academic_years.id"), nullable=False
    )
    total_students: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_attendance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    weak_subjects: Mapped[str | None] = mapped_column(Text, nullable=True)
    top_performers: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class PerformancePolicy(BaseModel):
    """Academic performance rules (PRD §2 global decisions).

    ``batch_id`` NULL = the branch's global default; a batch row overrides only
    the fields it sets (NULL = inherit). Precedence when resolving:
    competition / list > batch > global > built-in defaults.
    """

    __tablename__ = "performance_policies"

    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False, index=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("batches.id"), nullable=True, index=True
    )
    # "A" = absent counts as 0; "B" = absent test excluded
    absent_mode: Mapped[str | None] = mapped_column(String(1), nullable=True)
    # Option B: minimum % of selected tests attended to be ranked (0 disables)
    min_rank_attendance_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Tie-break subject order, e.g. ["Maths", "Physics", "Chemistry"]
    priority_subjects: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # attendance_high/medium, trend_flat_pp, ptm_attendance_low,
    # ptm_falling_pp, matrix_participation_pct
    thresholds: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class CompiledRankList(BaseModel):
    """A saved compiled rank list (PRD §4): several tests of one batch ranked
    together. The full result is stored as an immutable ``snapshot`` together
    with the mode used, the engine version and a fingerprint of every included
    test's results — reopening shows exactly what was saved, and "underlying
    data changed" is computed by comparing fingerprints."""

    __tablename__ = "compiled_rank_lists"

    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False, index=True
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("batches.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    absent_mode: Mapped[str] = mapped_column(String(1), nullable=False)
    test_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # mode source, min attendance, priority subjects used at generation time
    params: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    fingerprints: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    engine_version: Mapped[str] = mapped_column(String(10), nullable=False, default="1")
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PtmReport(BaseModel):
    """A generated PTM report for one student (PRD §5). ``snapshot`` freezes the
    report as generated (marks, standing, attendance, insight) with the engine
    version and per-test fingerprints, so "Outdated — regenerate" is computed.
    Teacher-editable parts (talking point, private notes, outcome, PDF toggles)
    live in their own columns and survive regeneration.

    Workflow ``state``: GENERATED → SHARED (admin shared it with a teacher) →
    DISCUSSED (meeting held, outcome recorded)."""

    __tablename__ = "ptm_reports"

    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False, index=True
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("batches.id"), nullable=False, index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("students.id"), nullable=False, index=True
    )
    period_from: Mapped[date] = mapped_column(Date, nullable=False)
    period_to: Mapped[date] = mapped_column(Date, nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="GENERATED")
    absent_mode: Mapped[str] = mapped_column(String(1), nullable=False)
    flag_color: Mapped[str | None] = mapped_column(String(10), nullable=True)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    fingerprints: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    engine_version: Mapped[str] = mapped_column(String(10), nullable=False, default="1")
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    talking_point: Mapped[str | None] = mapped_column(Text, nullable=True)  # teacher edit
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)          # private
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    include_notes_in_pdf: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    include_talking_point_in_pdf: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    shared_with: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True, index=True)
    shared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    discussed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MatrixCompetition(BaseModel):
    """A monthly, batch-wise group competition (PRD §6). Leaderboards are
    computed on read from test results; on Close the final leaderboard and the
    winner(s) are frozen into ``result``. ``state``: DRAFT → ACTIVE (groups +
    mode locked) → CLOSED (winner declared; admin may reopen, audited)."""

    __tablename__ = "matrix_competitions"

    branch_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("branch.id"), nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("batches.id"), nullable=False, index=True)
    month: Mapped[date] = mapped_column(Date, nullable=False)          # first day of the month
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    group_size: Mapped[int] = mapped_column(Integer, nullable=False)
    allow_plus_one: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    absent_mode: Mapped[str] = mapped_column(String(1), nullable=False)
    mode_source: Mapped[str] = mapped_column(String(20), nullable=False, default="batch")
    min_participation_pct: Mapped[float] = mapped_column(Float, nullable=False, default=60.0)
    test_rule: Mapped[str] = mapped_column(String(10), nullable=False, default="MONTH")  # MONTH | MANUAL
    test_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)           # MANUAL only
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    state: Mapped[str] = mapped_column(String(10), nullable=False, default="DRAFT")
    teacher_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)   # frozen leaderboard + winners


class MatrixGroup(BaseModel):
    __tablename__ = "matrix_groups"

    competition_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("matrix_competitions.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(30), nullable=False)
    emoji: Mapped[str | None] = mapped_column(String(16), nullable=True)
    color: Mapped[str | None] = mapped_column(String(16), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class MatrixMember(BaseModel):
    """A student's place in a group. ``counts_from`` (late joiner added after
    lock: earlier tests are not counted) and ``counts_until`` (left the batch:
    excluded from that date) bound which tests count for them."""

    __tablename__ = "matrix_members"
    __table_args__ = (UniqueConstraint("competition_id", "student_id", name="uq_matrix_member_student"),)

    competition_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("matrix_competitions.id"), nullable=False, index=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("matrix_groups.id"), nullable=False, index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("students.id"), nullable=False)
    counts_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    counts_until: Mapped[date | None] = mapped_column(Date, nullable=True)
