"""compiled_rank_lists — saved multi-test rank lists with result snapshots

Revision ID: 0078
Revises: 0077
Create Date: 2026-12-04

Academic Performance Suite slice 2 (PRD Module 2). Each saved list keeps the
tests, the absent mode and parameters used, an immutable snapshot of the
result, the engine version and a fingerprint per test (to show "underlying
data changed — regenerate" without triggers).
"""

import sqlalchemy as sa
from alembic import op

revision = "0078"
down_revision = "0077"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "compiled_rank_lists",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(), server_default="active", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("batches.id"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("absent_mode", sa.String(length=1), nullable=False),
        sa.Column("test_ids", sa.JSON(), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("fingerprints", sa.JSON(), nullable=False),
        sa.Column("engine_version", sa.String(length=10), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_compiled_rank_lists_branch_id", "compiled_rank_lists", ["branch_id"])
    op.create_index("ix_compiled_rank_lists_batch_id", "compiled_rank_lists", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_compiled_rank_lists_batch_id", table_name="compiled_rank_lists")
    op.drop_index("ix_compiled_rank_lists_branch_id", table_name="compiled_rank_lists")
    op.drop_table("compiled_rank_lists")
