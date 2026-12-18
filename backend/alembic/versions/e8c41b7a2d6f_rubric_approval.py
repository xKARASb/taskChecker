"""rubric approval, edit flag, and revision on the grading cache

Revision ID: e8c41b7a2d6f
Revises: c4a8e1b27d09
Create Date: 2026-12-18 08:55:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e8c41b7a2d6f"
down_revision: str | Sequence[str] | None = "c4a8e1b27d09"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("rubrics", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("approved", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column("edited", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(
            sa.Column("rubric_revision", sa.Integer(), server_default="1", nullable=False)
        )

    with op.batch_alter_table("rubric_jobs", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("rubric_revision", sa.Integer(), server_default="1", nullable=False)
        )

    with op.batch_alter_table("grading_results", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("rubric_revision", sa.Integer(), server_default="1", nullable=False)
        )
        batch_op.drop_constraint("uq_grading_results_cache", type_="unique")
        batch_op.create_unique_constraint(
            "uq_grading_results_cache",
            ["task_id", "task_version", "rubric_revision", "normalized_hash"],
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("grading_results", schema=None) as batch_op:
        batch_op.drop_constraint("uq_grading_results_cache", type_="unique")
        batch_op.create_unique_constraint(
            "uq_grading_results_cache",
            ["task_id", "task_version", "normalized_hash"],
        )
        batch_op.drop_column("rubric_revision")

    with op.batch_alter_table("rubric_jobs", schema=None) as batch_op:
        batch_op.drop_column("rubric_revision")

    with op.batch_alter_table("rubrics", schema=None) as batch_op:
        batch_op.drop_column("rubric_revision")
        batch_op.drop_column("edited")
        batch_op.drop_column("approved_at")
        batch_op.drop_column("approved")
