"""staff_attendance_policy — day-wise shifts, staff type, policy-evaluated days

Revision ID: 0076
Revises: 0075
Create Date: 2026-12-02

Staff Attendance & Late Fine FRS v1.0 (DOC-20261130): teachers are fined against
their first lecture of the day, non-teaching staff against that day's shift
start; every day carries flags (Late / Lecture Missed / Short Hours / Incomplete
/ Comp-Off / Manual Punch / No Shift); payroll includes everyone per staff type.

Schema:
- ``staff.staff_type`` (TEACHING | NON_TEACHING), backfilled: linked to a
  teacher, or in a department whose name mentions "teach" → TEACHING.
- ``staff_shift_patterns`` (7 rows per staff) + ``staff_shift_overrides``
  (one-day shift) + ``staff_attendance_policy`` (per-branch rules).
- ``staff_daily_attendance`` gains the stored evaluation columns.
- ``payroll_month_settings`` gains per-type required days;
  ``payroll_staff_month`` gains staff_type / late_days / comp_off_days /
  flag_counts.

Data: every live staff member is seeded a weekly pattern that reproduces what
they are judged against today, so nobody silently loses their shift:
start = their own ``shift_start`` or the institute default (08:00 Mon–Fri,
10:00 Sat/Sun — the current late-fine defaults), end = ``shift_end`` or 20:00,
weekly off = their ``weekly_off_days`` or Sunday. No minimum hours are seeded
(Short Hours stays off until the admin sets them).

Existing day rows are NOT re-evaluated here (``evaluated_at`` stays NULL and the
readers keep the legacy figures) — the FRS says past records change only when
the admin explicitly recalculates.
"""

import re
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None


def _base_cols() -> list[sa.Column]:
    """The standard BaseModel columns (db_conventions.md)."""
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(), server_default="active", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
    ]


def _hhmm(value: str | None) -> str | None:
    """Tolerant "HH:MM" normaliser (shift times were typed as 08.00 etc.)."""
    if not value:
        return None
    digits = re.findall(r"\d+", str(value))
    if len(digits) >= 2:
        h, m = int(digits[0]), int(digits[1])
    elif len(digits) == 1 and len(digits[0]) in (3, 4):
        d = digits[0].zfill(4)
        h, m = int(d[:2]), int(d[2:])
    else:
        return None
    if 0 <= h < 24 and 0 <= m < 60:
        return f"{h:02d}:{m:02d}"
    return None


def upgrade() -> None:
    false_ = sa.text("false")

    # ── staff.staff_type ────────────────────────────────────────────────────
    op.add_column("staff", sa.Column(
        "staff_type", sa.String(length=20), nullable=False, server_default="NON_TEACHING",
    ))

    # ── shift patterns / overrides / policy ────────────────────────────────
    op.create_table(
        "staff_shift_patterns",
        *_base_cols(),
        sa.Column("staff_id", sa.Uuid(), sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("is_weekly_off", sa.Boolean(), nullable=False, server_default=false_),
        sa.Column("shift_start", sa.String(length=5), nullable=True),
        sa.Column("shift_end", sa.String(length=5), nullable=True),
        sa.Column("min_work_minutes", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_staff_shift_patterns_staff_weekday", "staff_shift_patterns",
        ["staff_id", "weekday"], unique=True,
        postgresql_where=sa.text("is_deleted = false"),
        sqlite_where=sa.text("is_deleted = 0"),
    )

    op.create_table(
        "staff_shift_overrides",
        *_base_cols(),
        sa.Column("staff_id", sa.Uuid(), sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("override_date", sa.Date(), nullable=False),
        sa.Column("is_weekly_off", sa.Boolean(), nullable=False, server_default=false_),
        sa.Column("shift_start", sa.String(length=5), nullable=True),
        sa.Column("shift_end", sa.String(length=5), nullable=True),
        sa.Column("min_work_minutes", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_staff_shift_overrides_override_date", "staff_shift_overrides", ["override_date"],
    )
    op.create_index(
        "uq_staff_shift_overrides_staff_date", "staff_shift_overrides",
        ["staff_id", "override_date"], unique=True,
        postgresql_where=sa.text("is_deleted = false"),
        sqlite_where=sa.text("is_deleted = 0"),
    )

    op.create_table(
        "staff_attendance_policy",
        *_base_cols(),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("fine_mode", sa.String(length=10), nullable=False, server_default="fixed"),
        sa.Column("fixed_fine_amount", sa.Numeric(10, 2), nullable=False, server_default="200"),
        sa.Column("grace_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("half_day_enabled", sa.Boolean(), nullable=False, server_default=false_),
        sa.Column("half_day_minutes", sa.Integer(), nullable=False, server_default="240"),
        sa.Column("monthly_fine_cap", sa.Numeric(10, 2), nullable=True),
        sa.Column("default_min_work_minutes", sa.Integer(), nullable=True),
        sa.Column("comp_off_non_teaching", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("duplicate_punch_seconds", sa.Integer(), nullable=False, server_default="120"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_staff_attendance_policy_branch", "staff_attendance_policy", ["branch_id"],
        unique=True,
        postgresql_where=sa.text("is_deleted = false"),
        sqlite_where=sa.text("is_deleted = 0"),
    )

    # ── staff_daily_attendance evaluation columns ──────────────────────────
    with op.batch_alter_table("staff_daily_attendance") as b:
        b.add_column(sa.Column("staff_type", sa.String(length=20), nullable=True))
        b.add_column(sa.Column("shift_start_applied", sa.String(length=5), nullable=True))
        b.add_column(sa.Column("shift_end_applied", sa.String(length=5), nullable=True))
        b.add_column(sa.Column("min_work_minutes_applied", sa.Integer(), nullable=True))
        b.add_column(sa.Column("reference_kind", sa.String(length=10), nullable=True))
        b.add_column(sa.Column("reference_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("late_minutes", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("fine_amount", sa.Numeric(10, 2), nullable=False, server_default="0"))
        b.add_column(sa.Column("flags", sa.JSON(), nullable=True))
        b.add_column(sa.Column("manual_reason", sa.Text(), nullable=True))
        b.add_column(sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True))

    # ── payroll ─────────────────────────────────────────────────────────────
    with op.batch_alter_table("payroll_month_settings") as b:
        b.add_column(sa.Column("required_days_teaching", sa.Numeric(6, 1), nullable=True))
        b.add_column(sa.Column("required_days_non_teaching", sa.Numeric(6, 1), nullable=True))
    with op.batch_alter_table("payroll_staff_month") as b:
        b.add_column(sa.Column("staff_type", sa.String(length=20), nullable=True))
        b.add_column(sa.Column("late_days", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("comp_off_days", sa.Numeric(6, 1), nullable=False, server_default="0"))
        b.add_column(sa.Column("flag_counts", sa.JSON(), nullable=True))

    # ── data: staff_type backfill + seed weekly patterns ───────────────────
    bind = op.get_bind()
    staff_rows = bind.execute(sa.text(
        "SELECT s.id, s.branch_id, s.linked_teacher_id, s.shift_start, s.shift_end, "
        "s.weekly_off_days, d.name FROM staff s "
        "LEFT JOIN departments d ON d.id = s.department_id "
        "WHERE s.is_deleted = :f"
    ).bindparams(f=False)).fetchall()

    patterns = sa.table(
        "staff_shift_patterns",
        sa.column("id", sa.Uuid()), sa.column("staff_id", sa.Uuid()),
        sa.column("branch_id", sa.Uuid()), sa.column("weekday", sa.Integer()),
        sa.column("is_weekly_off", sa.Boolean()), sa.column("shift_start", sa.String()),
        sa.column("shift_end", sa.String()),
    )
    to_insert: list[dict] = []
    for sid, branch_id, linked_teacher, s_start, s_end, wo, dept_name in staff_rows:
        teaching = linked_teacher is not None or "teach" in (dept_name or "").lower()
        if teaching:
            bind.execute(
                sa.text("UPDATE staff SET staff_type = 'TEACHING' WHERE id = :i").bindparams(i=sid)
            )
        offs = {int(p) for p in (wo if wo is not None else "6").split(",") if p.strip().isdigit()}
        own_start, own_end = _hhmm(s_start), _hhmm(s_end) or "20:00"
        for wd in range(7):
            off = wd in offs
            start = None if off else (own_start or ("10:00" if wd >= 5 else "08:00"))
            to_insert.append({
                "id": uuid.uuid4(), "staff_id": sid, "branch_id": branch_id, "weekday": wd,
                "is_weekly_off": off, "shift_start": start,
                "shift_end": None if off else own_end,
            })
    if to_insert:
        op.bulk_insert(patterns, to_insert)


def downgrade() -> None:
    with op.batch_alter_table("payroll_staff_month") as b:
        for c in ("flag_counts", "comp_off_days", "late_days", "staff_type"):
            b.drop_column(c)
    with op.batch_alter_table("payroll_month_settings") as b:
        b.drop_column("required_days_non_teaching")
        b.drop_column("required_days_teaching")
    with op.batch_alter_table("staff_daily_attendance") as b:
        for c in (
            "evaluated_at", "manual_reason", "flags", "fine_amount", "late_minutes",
            "reference_at", "reference_kind", "min_work_minutes_applied",
            "shift_end_applied", "shift_start_applied", "staff_type",
        ):
            b.drop_column(c)
    op.drop_index("uq_staff_attendance_policy_branch", table_name="staff_attendance_policy")
    op.drop_table("staff_attendance_policy")
    op.drop_index("uq_staff_shift_overrides_staff_date", table_name="staff_shift_overrides")
    op.drop_index("ix_staff_shift_overrides_override_date", table_name="staff_shift_overrides")
    op.drop_table("staff_shift_overrides")
    op.drop_index("uq_staff_shift_patterns_staff_weekday", table_name="staff_shift_patterns")
    op.drop_table("staff_shift_patterns")
    op.drop_column("staff", "staff_type")
