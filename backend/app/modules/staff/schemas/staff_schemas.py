import uuid
from typing import Literal
from datetime import date

from pydantic import BaseModel, Field, field_validator

from app.modules.attendance.time_utils import normalize_hhmm


class DepartmentResponse(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    name: str
    id_range_start: int
    id_range_end: int
    model_config = {"from_attributes": True}


class DepartmentWithAllocation(DepartmentResponse):
    """Department + how full its code range is — powers the roster's
    per-department 'next ID' preview in the create dialog."""

    used: int
    next_emp_code: str | None = None  # None when the range is exhausted


class StaffCreate(BaseModel):
    branch_id: uuid.UUID
    first_name: str
    last_name: str = ""
    title: str | None = None
    department_id: uuid.UUID
    designation: str | None = None
    linked_teacher_id: uuid.UUID | None = None
    email: str | None = None
    phone: str | None = None
    # Optional explicit code. When omitted, the next code in the department's
    # reserved range is allocated. When given out of range, is_legacy_code=true.
    emp_code: str | None = None
    shift_start: str | None = None
    shift_end: str | None = None
    weekly_off_days: str | None = None
    # TEACHING | NON_TEACHING. Omitted → derived (linked teacher / teachers dept).
    staff_type: Literal["TEACHING", "NON_TEACHING"] | None = None

    # Store the First Lecture Start Time / shift end as canonical HH:MM however it
    # was typed (08:00, 08.00, 0800) so downstream late/OT calc never mis-reads it.
    @field_validator("shift_start", "shift_end")
    @classmethod
    def _normalize_shift(cls, v: str | None) -> str | None:
        return normalize_hhmm(v)


class StaffUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    title: str | None = None
    department_id: uuid.UUID | None = None
    designation: str | None = None
    linked_teacher_id: uuid.UUID | None = None
    email: str | None = None
    phone: str | None = None
    emp_code: str | None = None
    shift_start: str | None = None
    shift_end: str | None = None
    weekly_off_days: str | None = None
    staff_type: Literal["TEACHING", "NON_TEACHING"] | None = None

    @field_validator("shift_start", "shift_end")
    @classmethod
    def _normalize_shift(cls, v: str | None) -> str | None:
        return normalize_hhmm(v)


class StaffResponse(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    emp_code: str
    title: str | None = None
    first_name: str
    last_name: str
    department_id: uuid.UUID
    department_name: str | None = None
    designation: str | None = None
    linked_teacher_id: uuid.UUID | None = None
    email: str | None = None
    phone: str | None = None
    is_legacy_code: bool
    shift_start: str | None = None
    shift_end: str | None = None
    weekly_off_days: str | None = None
    staff_type: str = "NON_TEACHING"
    status: str
    model_config = {"from_attributes": True}


class LinkTeacherRequest(BaseModel):
    # None unlinks.
    teacher_id: uuid.UUID | None = None


class BulkStaffDelete(BaseModel):
    staff_ids: list[uuid.UUID]


class BulkDeleteSummary(BaseModel):
    deleted: int


class ImportSummary(BaseModel):
    imported: int
    skipped: int
    errors: list[str] = []


class StaffDayRegisterRow(BaseModel):
    staff_id: uuid.UUID
    emp_code: str
    name: str
    department: str
    in_time: str | None = None
    out_time: str | None = None
    work_minutes: int = 0
    ot_minutes: int = 0
    status: str
    missed_signoff: bool = False
    # Manual-entry audit trail (PDF3). entry_type: BIOMETRIC | MANUAL | None (no
    # entry yet). marked_by: "Name (Role)" for a manual entry, else None.
    entry_type: str | None = None
    marked_by: str | None = None
    marked_at: str | None = None
    manual_reason: str | None = None
    # Attendance policy (FRS): staff type, what lateness was judged against,
    # late minutes, fine and the day's flags.
    staff_type: str = "NON_TEACHING"
    shift_start: str | None = None
    shift_end: str | None = None
    reference_kind: str | None = None  # LECTURE | SHIFT
    reference: str | None = None  # "HH:MM"
    late_minutes: int = 0
    fine: float = 0.0
    # HR review (prior intimation spec): fine before a waiver + KEEP/WAIVE.
    fine_original: float = 0.0
    fine_decision: str | None = None
    flags: list[str] = []
    # The staff member's prior intimation of late arrival for the day.
    intimation: dict | None = None
    # Early-leave notice for the day (DOC-20261212 §4.2): {expected_arrival
    # (= leaving time), reason}.
    early_leave: dict | None = None


class StaffManualMarkRequest(BaseModel):
    staff_id: uuid.UUID
    day: date
    in_time: str   # "HH:MM" (24h), branch-local
    out_time: str | None = None
    # FRS §4.1: a manual punch needs a reason (device failure, forgot, …).
    reason: str = Field(min_length=3, max_length=500)


# ── Shifts / policy / exceptions (Staff Attendance & Late Fine FRS) ─────────

class ShiftDay(BaseModel):
    weekday: int = Field(ge=0, le=6)
    is_weekly_off: bool = False
    shift_start: str | None = None
    shift_end: str | None = None
    min_work_minutes: int | None = Field(default=None, ge=0, le=1440)


class StaffShiftRow(BaseModel):
    staff_id: uuid.UUID
    emp_code: str
    name: str
    department: str
    designation: str | None = None
    staff_type: str
    linked_teacher: bool
    configured: bool
    week: list[ShiftDay]


class ShiftWeekUpdate(BaseModel):
    staff_ids: list[uuid.UUID] = Field(min_length=1)
    days: list[ShiftDay] = Field(min_length=7, max_length=7)


class ShiftOverrideCreate(BaseModel):
    staff_id: uuid.UUID
    override_date: date
    is_weekly_off: bool = False
    shift_start: str | None = None
    shift_end: str | None = None
    min_work_minutes: int | None = Field(default=None, ge=0, le=1440)
    reason: str | None = None


class ShiftOverrideRow(ShiftOverrideCreate):
    id: uuid.UUID
    emp_code: str
    name: str


class AttendancePolicyResponse(BaseModel):
    branch_id: uuid.UUID
    fine_mode: str
    fixed_fine_amount: float
    grace_minutes: int
    half_day_enabled: bool
    half_day_minutes: int
    monthly_fine_cap: float | None = None
    default_min_work_minutes: int | None = None
    comp_off_non_teaching: bool
    duplicate_punch_seconds: int


class AttendancePolicyUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    fine_mode: Literal["fixed", "slab"] | None = None
    fixed_fine_amount: float | None = Field(default=None, ge=0, le=100000)
    grace_minutes: int | None = Field(default=None, ge=0, le=240)
    half_day_enabled: bool | None = None
    half_day_minutes: int | None = Field(default=None, ge=0, le=1440)
    monthly_fine_cap: float | None = Field(default=None, ge=0, le=1000000)
    default_min_work_minutes: int | None = Field(default=None, ge=0, le=1440)
    comp_off_non_teaching: bool | None = None
    duplicate_punch_seconds: int | None = Field(default=None, ge=0, le=3600)


class RecalculateRequest(BaseModel):
    start: date
    end: date
    staff_ids: list[uuid.UUID] | None = None


class RecalculateResponse(BaseModel):
    evaluated: int
    staff: int
    start: date
    end: date


class ExceptionRow(BaseModel):
    date: date
    staff_id: uuid.UUID
    emp_code: str
    name: str
    department: str
    designation: str | None = None
    staff_type: str
    shift_start: str | None = None
    shift_end: str | None = None
    reference_kind: str | None = None
    reference: str | None = None
    in_time: str | None = None
    out_time: str | None = None
    work_minutes: int = 0
    min_work_minutes: int | None = None
    late_minutes: int = 0
    fine: float = 0.0
    flags: list[str]
    manual_reason: str | None = None
    day_status: str


class ExceptionSummaryRow(BaseModel):
    staff_id: uuid.UUID
    emp_code: str
    name: str
    department: str
    designation: str | None = None
    staff_type: str
    present_days: int
    late_days: int
    fine_total: float
    fine_before_cap: float
    lecture_missed: int
    short_hours: int
    incomplete: int
    comp_off: int
    manual_punch: int
    no_shift: int


class ExceptionsResponse(BaseModel):
    start: date
    end: date
    rows: list[ExceptionRow]
    summary: list[ExceptionSummaryRow]
    totals: dict[str, float]
    unevaluated_days: int
    policy: dict


class StaffCalendarDay(BaseModel):
    date: date
    status: str
    in_time: str | None = None
    out_time: str | None = None
    shift_start: str | None = None
    shift_end: str | None = None
    late_minutes: int = 0
    fine: float = 0.0
    flags: list[str] = []


class StaffCalendarResponse(BaseModel):
    staff_id: uuid.UUID
    emp_code: str
    name: str
    staff_type: str
    year: int
    month: int
    days: list[StaffCalendarDay]
    fine_total: float


class ProductivitySummaryRow(BaseModel):
    emp_code: str
    initials: str
    teacher_name: str
    subject: str
    present_days: int
    total_lectures: int
    scheduled_minutes: int
    delivered_minutes: int


class ProductivityChartSlice(BaseModel):
    label: str
    lectures: int


class ProductivitySummaryResponse(BaseModel):
    start: str
    end: str
    rows: list[ProductivitySummaryRow]
    by_subject: list[ProductivityChartSlice]
    by_teacher: list[ProductivityChartSlice]
