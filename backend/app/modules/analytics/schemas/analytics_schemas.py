import uuid
from datetime import date, datetime

from pydantic import BaseModel


class StudentAnalyticsResponse(BaseModel):
    student_id: uuid.UUID
    branch_id: uuid.UUID
    academic_year_id: uuid.UUID
    total_attendance: int
    present_count: int
    absent_count: int
    late_count: int
    attendance_percentage: float
    total_tests: int
    average_score: float
    weak_topics: list[str] | None = None
    risk_score: float
    last_updated: datetime


class TeacherAnalyticsResponse(BaseModel):
    teacher_id: uuid.UUID
    branch_id: uuid.UUID
    academic_year_id: uuid.UUID
    total_lectures: int
    completed_lectures: int
    completion_rate: float
    avg_delay_minutes: float
    avg_student_attendance: float
    last_updated: datetime


class BatchAnalyticsResponse(BaseModel):
    batch_id: uuid.UUID
    branch_id: uuid.UUID
    academic_year_id: uuid.UUID
    total_students: int
    avg_attendance: float
    avg_score: float
    weak_subjects: list[str] | None = None
    top_performers: list[str] | None = None
    last_updated: datetime


class RiskStudentResponse(BaseModel):
    student_id: uuid.UUID
    risk_score: float
    attendance_percentage: float
    average_score: float


# ── Academic Performance suite ──────────────────────────────────────────────


class PerformancePolicyUpdate(BaseModel):
    """Partial update; omit a field to leave it unchanged, send null to inherit."""

    absent_mode: str | None = None
    min_rank_attendance_pct: float | None = None
    priority_subjects: list[str] | None = None
    thresholds: dict[str, float | None] | None = None
    ptm_request_approval: bool | None = None
    matrix_auto_close_days: int | None = None


class CompiledRankRequest(BaseModel):
    batch_id: uuid.UUID
    test_ids: list[uuid.UUID]
    absent_mode: str | None = None  # admin-only override; teachers must leave it unset
    name: str | None = None


class CompiledRenameRequest(BaseModel):
    name: str


class PtmGenerateRequest(BaseModel):
    batch_id: uuid.UUID
    student_ids: list[uuid.UUID] | None = None  # None/empty = the whole batch
    preset: str | None = None                   # "1m" | "2m"
    date_from: date | None = None
    date_to: date | None = None


class PtmUpdateRequest(BaseModel):
    talking_point: str | None = None
    notes: str | None = None
    outcome: str | None = None
    include_notes_in_pdf: bool | None = None
    include_talking_point_in_pdf: bool | None = None
    discussed: bool | None = None


class PtmShareRequest(BaseModel):
    user_id: uuid.UUID


class PtmPdfRequest(BaseModel):
    report_ids: list[uuid.UUID]
    cover: bool = False


class MatrixCreateRequest(BaseModel):
    batch_id: uuid.UUID
    month: date
    name: str | None = None
    group_size: int = 5
    allow_plus_one: bool = False
    absent_mode: str | None = None        # None = batch/global default
    min_participation_pct: float | None = None
    test_rule: str = "MONTH"              # MONTH | MANUAL
    test_ids: list[uuid.UUID] = []
    start_date: date | None = None
    end_date: date | None = None
    teacher_user_id: uuid.UUID | None = None


class MatrixSettingsRequest(BaseModel):
    name: str | None = None
    group_size: int | None = None
    allow_plus_one: bool | None = None
    absent_mode: str | None = None
    min_participation_pct: float | None = None
    test_rule: str | None = None
    test_ids: list[uuid.UUID] | None = None
    start_date: date | None = None
    end_date: date | None = None
    teacher_user_id: uuid.UUID | None = None


class MatrixGroupIn(BaseModel):
    id: uuid.UUID | None = None
    name: str
    emoji: str | None = None
    color: str | None = None
    student_ids: list[uuid.UUID] = []


class MatrixGroupsRequest(BaseModel):
    groups: list[MatrixGroupIn]


class MatrixLateJoinerRequest(BaseModel):
    group_id: uuid.UUID
    student_id: uuid.UUID


class MatrixReopenRequest(BaseModel):
    reason: str


class PtmRequestCreate(BaseModel):
    batch_id: uuid.UUID
    student_ids: list[uuid.UUID] | None = None  # None/[] = whole batch
    preset: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    reason: str | None = None


class PtmRequestDecision(BaseModel):
    note: str | None = None


class PtmJobCreate(BaseModel):
    batch_id: uuid.UUID
    student_ids: list[uuid.UUID] | None = None  # None/[] = whole batch
    preset: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    cover: bool = True
