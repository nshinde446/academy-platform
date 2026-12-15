import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database.base import BaseModel


class RawPunchLog(BaseModel):
    __tablename__ = "raw_punch_logs"

    device_id: Mapped[str] = mapped_column(String(100), nullable=False)
    sync_batch_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("students.id"), nullable=False
    )
    punch_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # Device-reported punch direction when available ("IN" / "OUT"). Many
    # devices omit it, so it's nullable and the day aggregator infers direction
    # (first punch = IN, last = OUT) when missing. See docs/biometric-attendance-design.md.
    direction: Mapped[str | None] = mapped_column(String(10), nullable=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )


class DailyAttendance(BaseModel):
    """Population campus-presence for one student on one LOCAL day (Layer 1).

    Canonical for a student's daily attendance %; per-lecture
    ``attendance_records`` are projected from this. Renders both reference
    exports (per-student timeline and classroom P/A register). See
    docs/biometric-attendance-design.md.
    """

    __tablename__ = "daily_attendance"
    __table_args__ = (
        UniqueConstraint(
            "student_id", "attendance_date", name="uq_daily_attendance_student_date"
        ),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("students.id"), nullable=False
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )
    # Branch-LOCAL calendar date this row represents (not UTC).
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    # First / last punch of the day (tz-aware UTC instants). NULL when absent;
    # last_out NULL also means "punched in, never out" (signoff=MISSING).
    first_in: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_out: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # PRESENT | LATE | ABSENT
    day_status: Mapped[str] = mapped_column(String(20), nullable=False)
    # COMPLETE | MISSING | NA  (NA = absent, no punches at all)
    signoff: Mapped[str] = mapped_column(String(20), nullable=False, default="NA")
    # BIOMETRIC | MANUAL | SYSTEM (SYSTEM = absent sweep)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="BIOMETRIC")
    # Set when a human edits the row; a MANUAL row is never clobbered by rebuild.
    override_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    override_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class StaffRawPunchLog(BaseModel):
    """Raw biometric punch for a staff member — the staff twin of
    ``RawPunchLog``. Staff badge on the same BioMax fleet as students; the
    ingest funnel resolves the device userId against ``Staff.emp_code`` and
    writes here instead of the student log. See docs/biometric-attendance-design.md.
    """

    __tablename__ = "staff_raw_punch_logs"

    device_id: Mapped[str] = mapped_column(String(100), nullable=False)
    sync_batch_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staff.id"), nullable=False
    )
    punch_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    direction: Mapped[str | None] = mapped_column(String(10), nullable=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )


class StaffDailyAttendance(BaseModel):
    """Campus-presence for one staff member on one LOCAL day — the staff twin of
    ``DailyAttendance``, extended with the work/OT/break minutes the
    TeamOffice-style reports need.

    ``day_status`` widens the student PRESENT/LATE/ABSENT set with HALF_DAY (work
    below the half-day threshold), WO (weekly-off), and HOLIDAY. Cutoffs are
    shift-based (per-staff ``shift_start`` / ``shift_end``) rather than the
    class-start used for students.
    """

    __tablename__ = "staff_daily_attendance"
    __table_args__ = (
        UniqueConstraint(
            "staff_id", "attendance_date", name="uq_staff_daily_attendance_staff_date"
        ),
    )

    staff_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staff.id"), nullable=False
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    first_in: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_out: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # PRESENT | LATE | ABSENT | HALF_DAY | WO | HOLIDAY
    day_status: Mapped[str] = mapped_column(String(20), nullable=False)
    # COMPLETE | MISSING | NA
    signoff: Mapped[str] = mapped_column(String(20), nullable=False, default="NA")
    # BIOMETRIC | MANUAL | SYSTEM
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="BIOMETRIC")
    # Derived durations (minutes) — mirror the e-TimeOffice WORK / OT / Break grid.
    work_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ot_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    break_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    override_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    override_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ── Policy evaluation (Staff Attendance & Late Fine FRS, mig 0076) ──────
    # Stamped by ``staff_policy_service`` each time the day is (re)built, so a
    # record carries WHY it was fined and stays frozen when a shift or lecture
    # changes later — until an admin explicitly recalculates.
    # ``evaluated_at`` NULL = a pre-policy row; readers fall back to the legacy
    # slab calculation for those so history is never silently rewritten.
    staff_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    shift_start_applied: Mapped[str | None] = mapped_column(String(5), nullable=True)
    shift_end_applied: Mapped[str | None] = mapped_column(String(5), nullable=True)
    min_work_minutes_applied: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # SHIFT (non-teaching) | LECTURE (teacher's first lecture) | NULL (none)
    reference_kind: Mapped[str | None] = mapped_column(String(10), nullable=True)
    reference_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    late_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    fine_amount: Mapped[float] = mapped_column(
        Numeric(10, 2), nullable=False, default=0, server_default="0"
    )
    # Subset of LATE / LECTURE_MISSED / SHORT_HOURS / INCOMPLETE / COMP_OFF /
    # MANUAL_PUNCH / NO_SHIFT.
    flags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    manual_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ── HR fine review (Prior Intimation spec, mig 0083) ────────────────────
    # KEEP | WAIVE | NULL (not reviewed). Kept separate from ``fine_amount`` so
    # a recalculation never wipes the decision, and the original fine stays on
    # record. ``staff_policy_service.day_figures`` applies a WAIVE (fine → 0),
    # so every report, the portal and payroll see the same figure.
    fine_decision: Mapped[str | None] = mapped_column(String(10), nullable=True)
    fine_decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    fine_decided_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    fine_decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class StaffLateIntimation(BaseModel):
    """A staff member's advance notice that they will arrive late on a day
    (Prior Intimation spec §2). It never cancels a fine by itself — the reason
    is shown against that day in the late-fine review so HR can keep or waive.

    One live notice per staff per day (re-submitting edits it); cancelling sets
    ``is_deleted``. Times are branch-local wall-clock ``HH:MM``."""

    __tablename__ = "staff_late_intimations"
    __table_args__ = (
        Index("ix_staff_late_intimations_branch_date", "branch_id", "intimation_date"),
    )

    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("staff.id"), nullable=False, index=True
    )
    intimation_date: Mapped[date] = mapped_column(Date, nullable=False)
    # The time: expected arrival for LATE_ARRIVAL, leaving time for EARLY_LEAVE.
    expected_arrival: Mapped[str] = mapped_column(String(5), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # LATE_ARRIVAL | EARLY_LEAVE (spec DOC-20261212 §4, migration 0084).
    kind: Mapped[str] = mapped_column(
        String(15), nullable=False, server_default="LATE_ARRIVAL", default="LATE_ARRIVAL"
    )


class StaffFirstLectureSetting(BaseModel):
    """A teacher's own First Lecture Time for one day (spec DOC-20261212 §5).

    When set, it replaces the timetable's first lecture as the late reference for
    that day, and it is the "First Lecture Time" printed in the Late Fine Report.
    One live row per teacher per day; ``regular_time`` records what the timetable
    said when it was set (audit)."""

    __tablename__ = "staff_first_lecture_settings"
    __table_args__ = (
        Index(
            "uq_staff_first_lecture_settings_staff_date", "staff_id", "lecture_date",
            unique=True,
            postgresql_where=text("is_deleted = false"),
            sqlite_where=text("is_deleted = 0"),
        ),
        Index("ix_staff_first_lecture_settings_branch_date", "branch_id", "lecture_date"),
    )

    branch_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("branch.id"), nullable=False)
    staff_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("staff.id"), nullable=False)
    lecture_date: Mapped[date] = mapped_column(Date, nullable=False)
    first_lecture_time: Mapped[str] = mapped_column(String(5), nullable=False)
    regular_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StaffShiftPattern(BaseModel):
    """A staff member's regular shift for one weekday (FRS §3). Seven rows per
    staff (Mon=0 … Sun=6), set once and editable any time. A weekly-off day
    carries no times. ``min_work_minutes`` drives only the Short Hours flag."""

    __tablename__ = "staff_shift_patterns"
    __table_args__ = (
        Index(
            "uq_staff_shift_patterns_staff_weekday", "staff_id", "weekday",
            unique=True,
            postgresql_where=text("is_deleted = false"),
            sqlite_where=text("is_deleted = 0"),
        ),
    )

    staff_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("staff.id"), nullable=False)
    branch_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("branch.id"), nullable=False)
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Mon … 6=Sun
    is_weekly_off: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    shift_start: Mapped[str | None] = mapped_column(String(5), nullable=True)  # "HH:MM"
    shift_end: Mapped[str | None] = mapped_column(String(5), nullable=True)
    min_work_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)


class StaffShiftOverride(BaseModel):
    """A one-day shift for a single date that beats the regular pattern (FRS §3
    "One-Day Override", scenario N10). May also turn the date into an off day."""

    __tablename__ = "staff_shift_overrides"
    __table_args__ = (
        Index(
            "uq_staff_shift_overrides_staff_date", "staff_id", "override_date",
            unique=True,
            postgresql_where=text("is_deleted = false"),
            sqlite_where=text("is_deleted = 0"),
        ),
    )

    staff_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("staff.id"), nullable=False)
    branch_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("branch.id"), nullable=False)
    override_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    is_weekly_off: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    shift_start: Mapped[str | None] = mapped_column(String(5), nullable=True)
    shift_end: Mapped[str | None] = mapped_column(String(5), nullable=True)
    min_work_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class StaffAttendancePolicy(BaseModel):
    """Per-branch staff attendance & late-fine rules (FRS §4.1 / §7). One live
    row per branch, created with the FRS defaults on first read. The
    "future-ready" toggles (grace, half-day, monthly cap) ship OFF so the client
    can switch them on without a release."""

    __tablename__ = "staff_attendance_policy"
    __table_args__ = (
        Index(
            "uq_staff_attendance_policy_branch", "branch_id",
            unique=True,
            postgresql_where=text("is_deleted = false"),
            sqlite_where=text("is_deleted = 0"),
        ),
    )

    branch_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("branch.id"), nullable=False)
    # fixed = one amount per late day (FRS) | slab = the legacy minutes bands.
    fine_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="slab")
    fixed_fine_amount: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=200)
    grace_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    half_day_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    half_day_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=240)
    # NULL = no cap. Caps one staff member's late fine per month.
    monthly_fine_cap: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    # Used when a shift row has no minimum of its own; NULL = no Short Hours check.
    default_min_work_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comp_off_non_teaching: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Punches closer together than this are one punch (FRS §9 duplicates).
    duplicate_punch_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)


class AttendanceRecord(BaseModel):
    __tablename__ = "attendance_records"

    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("students.id"), nullable=False
    )
    lecture_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("lectures.id"), nullable=False
    )
    attendance_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="ABSENT"
    )
    marked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    marked_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="MANUAL"
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )


class AttendanceException(BaseModel):
    __tablename__ = "attendance_exceptions"

    student_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("students.id"), nullable=False
    )
    lecture_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("lectures.id"), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    resolved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("branch.id"), nullable=False
    )


class LateFineSlab(BaseModel):
    """A fine slab for the Staff Late Fine Report (requirement §2). Configurable
    so the client can change amounts/bands without a code release; seeded with the
    three fined bands. ``max_minutes`` is NULL for the open-ended top band (11+).
    Late minutes of 0 or less carry no fine and need no row."""

    __tablename__ = "late_fine_slabs"

    min_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    max_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fine_amount: Mapped[float] = mapped_column(Float, nullable=False)
    color_hex: Mapped[str] = mapped_column(String(7), nullable=False)  # e.g. #BDD7EE
    label: Mapped[str] = mapped_column(String(50), nullable=False)
