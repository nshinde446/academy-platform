"""performance_policies — absent mode, ranking and flag thresholds

Revision ID: 0077
Revises: 0076
Create Date: 2026-12-04

Academic Performance Suite slice 1 (PRD Analytics / Rank List / PTM / MATRIX
v1.0, docs/academic-performance-suite.md). One row per scope: ``batch_id`` NULL
is the branch-wide default, a batch row overrides only the fields it sets.
No rows are seeded — the service falls back to built-in defaults (mode B,
50% minimum attendance for ranking, PRD thresholds) until an admin saves.
"""

import sqlalchemy as sa
from alembic import op

revision = "0077"
down_revision = "0076"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "performance_policies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(), server_default="active", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("batches.id"), nullable=True),
        sa.Column("absent_mode", sa.String(length=1), nullable=True),
        sa.Column("min_rank_attendance_pct", sa.Float(), nullable=True),
        sa.Column("priority_subjects", sa.JSON(), nullable=True),
        sa.Column("thresholds", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_performance_policies_branch_id", "performance_policies", ["branch_id"])
    op.create_index("ix_performance_policies_batch_id", "performance_policies", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_performance_policies_batch_id", table_name="performance_policies")
    op.drop_index("ix_performance_policies_branch_id", table_name="performance_policies")
    op.drop_table("performance_policies")
