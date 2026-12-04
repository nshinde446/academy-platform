"""ptm_reports — generated PTM reports with snapshots and teacher workflow

Revision ID: 0079
Revises: 0078
Create Date: 2026-12-04

Academic Performance Suite slice 3 (PRD Module 3). One row per generated
student report: frozen snapshot + fingerprints (for "Outdated"), the absent
mode used, the flag colour (for the inbox), teacher edits (talking point,
private notes, outcome, PDF toggles) and the share/discuss workflow.
"""

import sqlalchemy as sa
from alembic import op

revision = "0079"
down_revision = "0078"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ptm_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(), server_default="active", nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("batches.id"), nullable=False),
        sa.Column("student_id", sa.Uuid(), sa.ForeignKey("students.id"), nullable=False),
        sa.Column("period_from", sa.Date(), nullable=False),
        sa.Column("period_to", sa.Date(), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column("absent_mode", sa.String(length=1), nullable=False),
        sa.Column("flag_color", sa.String(length=10), nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("fingerprints", sa.JSON(), nullable=False),
        sa.Column("engine_version", sa.String(length=10), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("talking_point", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("include_notes_in_pdf", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("include_talking_point_in_pdf", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("shared_with", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("shared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discussed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("branch_id", "batch_id", "student_id", "shared_with"):
        op.create_index(f"ix_ptm_reports_{col}", "ptm_reports", [col])


def downgrade() -> None:
    for col in ("shared_with", "student_id", "batch_id", "branch_id"):
        op.drop_index(f"ix_ptm_reports_{col}", table_name="ptm_reports")
    op.drop_table("ptm_reports")
