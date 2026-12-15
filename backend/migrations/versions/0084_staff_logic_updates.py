"""staff_logic_updates — early leave, teacher first lecture time, automatic stars

Revision ID: 0084
Revises: 0083
Create Date: 2026-12-15

Feature Specification DOC-20261212 (Staff, Teacher Portal and Rank List).

- ``staff_late_intimations.kind``: LATE_ARRIVAL | EARLY_LEAVE (§4). Existing
  rows are late arrivals.
- New ``staff_first_lecture_settings``: a teacher's own First Lecture Time for a
  day (§5), used as that day's late reference.
- ``assessment_item_master.star_value`` / ``auto_key`` and
  ``self_assessments.star_breakdown``: automatic Star award (§6).

Leave type WOF/LEAVE (§2), automatic WOF marking (§3) and the rank list (§7)
need no schema change. Additive. Reversible.
"""

import sqlalchemy as sa
from alembic import op

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "staff_late_intimations",
        sa.Column("kind", sa.String(15), server_default="LATE_ARRIVAL", nullable=False),
    )

    op.create_table(
        "staff_first_lecture_settings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(), server_default="active", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("staff_id", sa.Uuid(), sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("lecture_date", sa.Date(), nullable=False),
        sa.Column("first_lecture_time", sa.String(5), nullable=False),
        sa.Column("regular_time", sa.String(5), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("set_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "uq_staff_first_lecture_settings_staff_date",
        "staff_first_lecture_settings", ["staff_id", "lecture_date"],
        unique=True, postgresql_where=sa.text("is_deleted = false"),
    )
    op.create_index(
        "ix_staff_first_lecture_settings_branch_date",
        "staff_first_lecture_settings", ["branch_id", "lecture_date"],
    )

    op.add_column("assessment_item_master", sa.Column("star_value", sa.Numeric(5, 2), nullable=True))
    op.add_column("assessment_item_master", sa.Column("auto_key", sa.String(30), nullable=True))
    op.add_column("self_assessments", sa.Column("star_breakdown", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("self_assessments", "star_breakdown")
    op.drop_column("assessment_item_master", "auto_key")
    op.drop_column("assessment_item_master", "star_value")
    op.drop_index(
        "ix_staff_first_lecture_settings_branch_date", table_name="staff_first_lecture_settings")
    op.drop_index(
        "uq_staff_first_lecture_settings_staff_date", table_name="staff_first_lecture_settings")
    op.drop_table("staff_first_lecture_settings")
    op.drop_column("staff_late_intimations", "kind")
