"""staff_leave_all_departments — leave + WOF keyed by staff, not only teachers

Revision ID: 0082
Revises: 0081
Create Date: 2026-12-08

Staff portal for every department (housekeeping, security, office, …), not only
teachers. Leave requests and Weekly-Off openings were keyed by ``teachers.id``,
so a non-teaching staff member had nowhere to store them.

- ``teacher_leaves``: add ``staff_id`` (FK staff, indexed) and make
  ``teacher_id`` nullable. Teacher rows keep ``teacher_id`` (scheduling reads it
  to block lectures); non-teaching rows carry only ``staff_id``.
- ``teacher_wof_openings``: same — add ``staff_id`` (unique), ``teacher_id``
  nullable.
- Backfill ``staff_id`` on existing rows from ``staff.linked_teacher_id``.

Additive and nullable — existing rows and readers keep working. Reversible
(downgrade removes non-teaching rows, which have no teacher_id).
"""

import sqlalchemy as sa
from alembic import op

revision = "0082"
down_revision = "0081"
branch_labels = None
depends_on = None


def _backfill(table: str) -> None:
    op.execute(
        f"""
        UPDATE {table} AS t
        SET staff_id = s.id
        FROM staff AS s
        WHERE t.staff_id IS NULL
          AND t.teacher_id IS NOT NULL
          AND s.linked_teacher_id = t.teacher_id
          AND s.is_deleted = false
        """
    )


def upgrade() -> None:
    op.add_column("teacher_leaves", sa.Column("staff_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_teacher_leaves_staff_id", "teacher_leaves", "staff", ["staff_id"], ["id"]
    )
    op.create_index("ix_teacher_leaves_staff_id", "teacher_leaves", ["staff_id"])
    op.alter_column("teacher_leaves", "teacher_id", existing_type=sa.Uuid(), nullable=True)
    _backfill("teacher_leaves")

    op.add_column("teacher_wof_openings", sa.Column("staff_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_teacher_wof_openings_staff_id", "teacher_wof_openings", "staff",
        ["staff_id"], ["id"],
    )
    op.alter_column(
        "teacher_wof_openings", "teacher_id", existing_type=sa.Uuid(), nullable=True
    )
    _backfill("teacher_wof_openings")
    op.create_unique_constraint(
        "uq_wof_opening_staff", "teacher_wof_openings", ["staff_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_wof_opening_staff", "teacher_wof_openings", type_="unique")
    op.execute("DELETE FROM teacher_wof_openings WHERE teacher_id IS NULL")
    op.alter_column(
        "teacher_wof_openings", "teacher_id", existing_type=sa.Uuid(), nullable=False
    )
    op.drop_constraint(
        "fk_teacher_wof_openings_staff_id", "teacher_wof_openings", type_="foreignkey"
    )
    op.drop_column("teacher_wof_openings", "staff_id")

    op.execute("DELETE FROM teacher_leaves WHERE teacher_id IS NULL")
    op.alter_column("teacher_leaves", "teacher_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_index("ix_teacher_leaves_staff_id", table_name="teacher_leaves")
    op.drop_constraint("fk_teacher_leaves_staff_id", "teacher_leaves", type_="foreignkey")
    op.drop_column("teacher_leaves", "staff_id")
