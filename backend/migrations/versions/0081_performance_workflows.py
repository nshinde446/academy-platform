"""performance workflows — PTM requests, background jobs, workflow options

Revision ID: 0081
Revises: 0080
Create Date: 2026-12-04

PTM request/approval (PRD 5.3, optional academy setting), background jobs for
bulk PTM PDFs (PRD 5.7), MATRIX auto-close options + month-end reminder marker.
All additive.
"""

import sqlalchemy as sa
from alembic import op

revision = "0081"
down_revision = "0080"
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
    op.add_column("performance_policies", sa.Column("ptm_request_approval", sa.Boolean(), nullable=True))
    op.add_column("performance_policies", sa.Column("matrix_auto_close_days", sa.Integer(), nullable=True))
    op.add_column("matrix_competitions", sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "ptm_requests",
        *_base(),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("batches.id"), nullable=False),
        sa.Column("student_ids", sa.JSON(), nullable=False),
        sa.Column("period_from", sa.Date(), nullable=False),
        sa.Column("period_to", sa.Date(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("state", sa.String(length=12), nullable=False),
        sa.Column("decided_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("report_ids", sa.JSON(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ptm_requests_branch_id", "ptm_requests", ["branch_id"])
    op.create_index("ix_ptm_requests_batch_id", "ptm_requests", ["batch_id"])
    op.create_index("ix_ptm_requests_requested_by", "ptm_requests", ["requested_by"])

    op.create_table(
        "perf_jobs",
        *_base(),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branch.id"), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("phase", sa.String(length=40), nullable=True),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("done", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=300), nullable=True),
        sa.Column("file_name", sa.String(length=200), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_perf_jobs_branch_id", "perf_jobs", ["branch_id"])


def downgrade() -> None:
    op.drop_index("ix_perf_jobs_branch_id", table_name="perf_jobs")
    op.drop_table("perf_jobs")
    op.drop_index("ix_ptm_requests_requested_by", table_name="ptm_requests")
    op.drop_index("ix_ptm_requests_batch_id", table_name="ptm_requests")
    op.drop_index("ix_ptm_requests_branch_id", table_name="ptm_requests")
    op.drop_table("ptm_requests")
    op.drop_column("matrix_competitions", "reminded_at")
    op.drop_column("performance_policies", "matrix_auto_close_days")
    op.drop_column("performance_policies", "ptm_request_approval")
