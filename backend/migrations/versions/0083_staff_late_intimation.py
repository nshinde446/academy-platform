"""staff_late_intimation — prior intimation of late arrival + HR fine review

Revision ID: 0083
Revises: 0082
Create Date: 2026-12-09

Staff Prior Intimation & Late Fine Review spec (8 Dec 2026).

- New ``staff_late_intimations``: a staff member's advance notice that they
  will be late on a day (expected arrival time + reason).
- ``staff_daily_attendance``: add the HR decision on that day's fine
  (``fine_decision`` KEEP | WAIVE, note, who, when). The original
  ``fine_amount`` is untouched; readers apply a waiver.

Additive and nullable. Reversible.
"""

import sqlalchemy as sa
from alembic import op

revision = "0083"
down_revision = "0082"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "staff_late_intimations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(), server_default="active", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("staff_id", sa.Uuid(), sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("intimation_date", sa.Date(), nullable=False),
        sa.Column("expected_arrival", sa.String(5), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_staff_late_intimations_staff_id", "staff_late_intimations", ["staff_id"]
    )
    op.create_index(
        "ix_staff_late_intimations_branch_date",
        "staff_late_intimations", ["branch_id", "intimation_date"],
    )

    op.add_column("staff_daily_attendance", sa.Column("fine_decision", sa.String(10), nullable=True))
    op.add_column("staff_daily_attendance", sa.Column("fine_decision_note", sa.Text(), nullable=True))
    op.add_column("staff_daily_attendance", sa.Column("fine_decided_by", sa.Uuid(), nullable=True))
    op.add_column(
        "staff_daily_attendance",
        sa.Column("fine_decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_staff_daily_attendance_fine_decided_by", "staff_daily_attendance", "users",
        ["fine_decided_by"], ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_staff_daily_attendance_fine_decided_by", "staff_daily_attendance", type_="foreignkey"
    )
    for col in ("fine_decided_at", "fine_decided_by", "fine_decision_note", "fine_decision"):
        op.drop_column("staff_daily_attendance", col)
    op.drop_index("ix_staff_late_intimations_branch_date", table_name="staff_late_intimations")
    op.drop_index("ix_staff_late_intimations_staff_id", table_name="staff_late_intimations")
    op.drop_table("staff_late_intimations")
