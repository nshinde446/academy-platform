import uuid
from datetime import datetime

from pydantic import BaseModel


class QuestionCreate(BaseModel):
    content: str
    options: dict | None = None
    correct_answer: str
    explanation: str | None = None
    subject_id: uuid.UUID
    topic_id: uuid.UUID | None = None
    difficulty: str = "MEDIUM"
    blooms_taxonomy: str = "REMEMBER"
    concept_tags: list[str] | None = None


class QuestionUpdate(BaseModel):
    content: str | None = None
    options: dict | None = None
    correct_answer: str | None = None
    explanation: str | None = None
    subject_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    difficulty: str | None = None
    blooms_taxonomy: str | None = None
    concept_tags: list[str] | None = None
    review_status: str | None = None


class QuestionResponse(BaseModel):
    id: uuid.UUID
    content: str
    options: dict | None = None
    correct_answer: str
    explanation: str | None = None
    subject_id: uuid.UUID
    topic_id: uuid.UUID | None = None
    difficulty: str
    blooms_taxonomy: str
    concept_tags: list[str] | None = None
    source: str | None = None
    source_ref: str | None = None
    diagram_ref: str | None = None
    review_status: str
    quality_score: float | None = None
    branch_id: uuid.UUID
    academic_year_id: uuid.UUID
    status: str
    model_config = {"from_attributes": True}


class QuestionBulkAction(BaseModel):
    """Bulk approve / reject payload."""
    question_ids: list[uuid.UUID]


class QuestionBulkResult(BaseModel):
    updated: int
    skipped: list[uuid.UUID] = []


class TestSubjectInput(BaseModel):
    """A subject on a test plus its per-subject total marks (per-subject flow)."""

    subject_id: uuid.UUID
    total_marks: float


class TestCreate(BaseModel):
    name: str
    description: str | None = None
    paper_type: str = "TEST"  # DPP | CPP | TEST
    # A test covers one or many batches. `batch_ids` is the per-subject Test
    # Portal flow (multi-batch); the legacy single `batch_id` (paper composer /
    # OMR) still works. The primary batch_id is the first of batch_ids.
    batch_id: uuid.UUID | None = None
    batch_ids: list[uuid.UUID] | None = None
    # A test covers one or more subjects (full multi-subject). Three accepted
    # shapes: `subjects` ({subject_id, total_marks} — per-subject flow),
    # `subject_ids` (multi, no per-subject marks), or the legacy single
    # `subject_id` (paper composer). The primary subject_id is the first.
    subject_id: uuid.UUID | None = None
    subject_ids: list[uuid.UUID] | None = None
    subjects: list[TestSubjectInput] | None = None
    scheduled_at: datetime | None = None
    duration_minutes: int = 60
    total_marks: float = 100.0
    # JEE question style: MCQ_ONLY | MCQ_NUMERICAL | NA. Only a JEE batch may set
    # a non-NA value; validated server-side against the selected batches.
    question_type: str = "NA"
    # OMR sheet layout the ZipGrade CSV is scanned against ("50Q" | "100Q").
    omr_type: str | None = None
    # Optional link back to the lecture this paper was generated from
    # (set by the lectures "Generate DPP" flow → DPP-coverage metric).
    source_lecture_id: uuid.UUID | None = None


class TestResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None = None
    paper_type: str
    batch_id: uuid.UUID
    batch_ids: list[uuid.UUID] = []
    subject_id: uuid.UUID
    subject_ids: list[uuid.UUID] = []
    scheduled_at: datetime | None = None
    duration_minutes: int
    total_marks: float
    question_type: str = "NA"
    omr_type: str | None = None
    answer_key_file: str | None = None
    test_status: str
    branch_id: uuid.UUID
    academic_year_id: uuid.UUID
    source_lecture_id: uuid.UUID | None = None
    status: str
    model_config = {"from_attributes": True}


class AutoPickRequest(BaseModel):
    """Composer auto-pick: draw N questions from the bank by facets (M4).

    Either pass `difficulty_mix` (e.g. {"EASY": 4, "MEDIUM": 6, "HARD": 2})
    for a balanced paper, or `count` for any-difficulty selection. Picks
    are randomized server-side and exclude `exclude_ids` (used by
    reshuffle / swap). Defaults to approved questions only.
    """

    subject_id: uuid.UUID | None = None
    class_label: str | None = None
    topic: str | None = None
    exam_type: str | None = None
    review_status: str = "approved"
    difficulty_mix: dict[str, int] | None = None
    count: int | None = None
    exclude_ids: list[uuid.UUID] = []


class TestQuestionAdd(BaseModel):
    question_id: uuid.UUID
    marks_allocated: float = 1.0
    order: int = 0


class TestQuestionsAdd(BaseModel):
    questions: list[TestQuestionAdd]


class MarkSubmit(BaseModel):
    student_id: uuid.UUID
    marks_obtained: float
    is_absent: bool = False


class MarkBatchSubmit(BaseModel):
    marks: list[MarkSubmit]


class MarkResponse(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    test_id: uuid.UUID
    marks_obtained: float
    max_marks: float
    percentage: float
    grade: str | None = None
    is_absent: bool
    marked_at: datetime | None = None
    branch_id: uuid.UUID
    academic_year_id: uuid.UUID
    status: str
    model_config = {"from_attributes": True}


class ResponseSubmit(BaseModel):
    """One student's answer to one question on a test."""

    student_id: uuid.UUID
    question_id: uuid.UUID
    selected_answer: str | None = None


class ResponseBulkSubmit(BaseModel):
    """Bulk submit per-question responses (Tier 11).

    Auto-rolls up to StudentMark on the server. Replaces existing
    responses for the same (student, test, question) triple (so re-runs
    are idempotent).
    """

    responses: list[ResponseSubmit]


class ResponseBulkResult(BaseModel):
    test_id: uuid.UUID
    inserted: int
    updated: int
    students_marked: int
    errors: list[str] = []


class StudentResponseRow(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    test_id: uuid.UUID
    question_id: uuid.UUID
    selected_answer: str | None = None
    is_correct: bool
    marks_obtained: float
    submitted_at: datetime | None = None
    branch_id: uuid.UUID
    academic_year_id: uuid.UUID
    status: str
    model_config = {"from_attributes": True}


class TestReportResponse(BaseModel):
    test_id: uuid.UUID
    total_students: int
    appeared: int
    absent: int
    average: float
    highest: float
    lowest: float
    pass_count: int
    fail_count: int


# ── Test Portal: CSV upload + rank list ─────────────────────────────────────


class UploadResultSummary(BaseModel):
    """Outcome counts after a ZipGrade CSV upload (§4.4)."""
    matched: int
    needs_review: int
    absent: int
    total_rows: int
    # Students scanned more than once (one human-readable line each).
    duplicates: list[str] = []


class SubjectUploadSummary(BaseModel):
    """Outcome of a per-subject marks CSV upload (Test Portal spec, Section 2)."""
    subject_id: uuid.UUID
    matched: int
    unmatched: int
    absent: int
    # Rows rejected for bad marks (not a number / above the subject total).
    errors: list[str] = []
    # True once every subject of the test has marks → status "Results Ready".
    all_subjects_uploaded: bool


class RankRow(BaseModel):
    rank: int | None = None  # null for absentees
    student_id: uuid.UUID
    prn: str | None = None
    name: str
    marks_obtained: float | None = None
    percentage: float | None = None
    absent: bool = False
    # Per-subject marks keyed by subject name (per-subject flow); None = absent for
    # that subject. Empty for an OMR/single-total test.
    subject_marks: dict[str, float | None] = {}
    # The student's batch among the test's batches (DOC-20261212 §7.2/§7.3).
    batch_id: uuid.UUID | None = None
    batch_name: str | None = None
    batch_color: str | None = None


class RankBatch(BaseModel):
    batch_id: uuid.UUID
    name: str
    color: str  # "#RRGGBB" light tint, one per batch


class TieBreakPlan(BaseModel):
    stream: str  # PCM | PCB
    order: list[str] = []  # subjects checked, in order, when totals are equal


class SubjectColumn(BaseModel):
    subject_id: uuid.UUID
    subject_name: str
    total_marks: float | None = None


class TestUpdate(BaseModel):
    """Editable test header fields (Test Portal edit). Batches and subjects are
    fixed once created — changing them would orphan uploaded marks."""
    name: str | None = None
    scheduled_at: datetime | None = None
    total_marks: float | None = None
    omr_type: str | None = None
    # Per-subject flow: {subject_id: total_marks}; the overall total becomes
    # their sum.
    subject_totals: dict[uuid.UUID, float] | None = None


class PortalTestSummary(BaseModel):
    """Result counts for one test in the Test Portal list."""
    test_id: uuid.UUID
    appeared: int
    absent: int
    needs_review: int


class ClearResultsResult(BaseModel):
    cleared: int


class ReviewRow(BaseModel):
    id: uuid.UUID
    csv_prn: str | None = None
    csv_name: str | None = None
    resolved: bool = False


class RankListResponse(BaseModel):
    test_id: uuid.UUID
    test_name: str
    total_marks: float
    subjects: list[SubjectColumn] = []  # per-subject columns (per-subject flow)
    ranked: list[RankRow]       # appeared, highest → lowest
    absentees: list[RankRow]    # grouped at the bottom
    needs_review: list[ReviewRow]  # unmatched CSV rows (excluded from ranking)
    batches: list[RankBatch] = []
    multi_batch: bool = False  # one test for several batches → show batch per student
    tie_break: TieBreakPlan | None = None


class ResolveReviewRequest(BaseModel):
    """Assign an unmatched ZipGrade row to a student (PR-B)."""
    student_id: uuid.UUID


class ResolveReviewResult(BaseModel):
    resolved: bool
    student_id: uuid.UUID
    marks_obtained: float


class AnswerKeyInfo(BaseModel):
    """Result of an answer-key upload."""
    answer_key_file: str
    filename: str
