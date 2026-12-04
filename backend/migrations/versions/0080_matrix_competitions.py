"""matrix competitions — monthly batch group competitions

Revision ID: 0080
Revises: 0079
Create Date: 2026-12-04

Academic Performance Suite slice 4 (PRD Module 4): competitions (mode, group
size, test rule, participation minimum, state, frozen result), groups and
members (with counting windows for late joiners / leavers).
"""

import sqlalchemy as sa
from alembic import op

revision = "0080"
down_revision = "0079"
branch_labels = None
depends_on = None


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(), server_default="active", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "matrix_competitions",
        *_base(),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("batches.id"), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("group_size", sa.Integer(), nullable=False),
        sa.Column("allow_plus_one", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("absent_mode", sa.String(length=1), nullable=False),
        sa.Column("mode_source", sa.String(length=20), nullable=False),
        sa.Column("min_participation_pct", sa.Float(), nullable=False),
        sa.Column("test_rule", sa.String(length=10), nullable=False),
        sa.Column("test_ids", sa.JSON(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("teacher_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_matrix_competitions_branch_id", "matrix_competitions", ["branch_id"])
    op.create_index("ix_matrix_competitions_batch_id", "matrix_competitions", ["batch_id"])
    op.create_table(
        "matrix_groups",
        *_base(),
        sa.Column("competition_id", sa.Uuid(), sa.ForeignKey("matrix_competitions.id"), nullable=False),
        sa.Column("name", sa.String(length=30), nullable=False),
        sa.Column("emoji", sa.String(length=16), nullable=True),
        sa.Column("color", sa.String(length=16), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_matrix_groups_competition_id", "matrix_groups", ["competition_id"])
    op.create_table(
        "matrix_members",
        *_base(),
        sa.Column("competition_id", sa.Uuid(), sa.ForeignKey("matrix_competitions.id"), nullable=False),
        sa.Column("group_id", sa.Uuid(), sa.ForeignKey("matrix_groups.id"), nullable=False),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id"), nullable=False),
        sa.Column("counts_from", sa.Date(), nullable=True),
        sa.Column("counts_until", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("competition_id", "student_id", name="uq_matrix_member_student"),
    )
    op.create_index("ix_matrix_members_competition_id", "matrix_members", ["competition_id"])
    op.create_index("ix_matrix_members_group_id", "matrix_members", ["group_id"])


def downgrade() -> None:
    op.drop_index("ix_matrix_members_group_id", table_name="matrix_members")
    op.drop_index("ix_matrix_members_competition_id", table_name="matrix_members")
    op.drop_table("matrix_members")
    op.drop_index("ix_matrix_groups_competition_id", table_name="matrix_groups")
    op.drop_table("matrix_groups")
    op.drop_index("ix_matrix_competitions_batch_id", table_name="matrix_competitions")
    op.drop_index("ix_matrix_competitions_branch_id", table_name="matrix_competitions")
    op.drop_table("matrix_competitions")
