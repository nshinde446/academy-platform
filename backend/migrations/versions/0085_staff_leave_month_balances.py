"""staff_leave_month_balances — frozen monthly leave balance for closed months

Revision ID: 0085
Revises: 0084
Create Date: 2026-12-22

Feature Specification DOC-20261221 §1 (leave carry-forward + Opening Balance).
The balance is calculated live month by month:

    Total Available = Carry-Forward + Current Month Leave (+ holidays worked)
    Remaining       = Total Available − Leave Taken  → next month's Carry-Forward

When a payroll month is CLOSED its figures are stored here so a later edit of
the Opening Balance only changes months that are still open (point 4).
Reopening the month deletes its row. Additive. Reversible.
"""

import sqlalchemy as sa
from alembic import op

revision = "0085"
down_revision = "0084"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "staff_leave_month_balances",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(), server_default="active", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("staff_id", sa.Uuid(), sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("required_days", sa.Numeric(5, 1), nullable=False),
        sa.Column("carry_forward", sa.Numeric(6, 1), nullable=False),
        sa.Column("current_month", sa.Numeric(6, 1), nullable=False),
        sa.Column("worked_off_days", sa.Numeric(6, 1), nullable=False),
        sa.Column("taken", sa.Numeric(6, 1), nullable=False),
        sa.Column("closing", sa.Numeric(6, 1), nullable=False),
    )
    op.create_index(
        "uq_staff_leave_month_balance",
        "staff_leave_month_balances", ["staff_id", "year", "month"],
        unique=True, postgresql_where=sa.text("is_deleted = false"),
    )
    op.create_index(
        "ix_staff_leave_month_balance_branch_ym",
        "staff_leave_month_balances", ["branch_id", "year", "month"],
    )


def downgrade() -> None:
    op.drop_index("ix_staff_leave_month_balance_branch_ym", table_name="staff_leave_month_balances")
    op.drop_index("uq_staff_leave_month_balance", table_name="staff_leave_month_balances")
    op.drop_table("staff_leave_month_balances")
