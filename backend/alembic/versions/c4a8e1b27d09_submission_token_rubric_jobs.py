"""submission access token and rubric job status

Revision ID: c4a8e1b27d09
Revises: 74e9423d53e7
Create Date: 2026-12-17 21:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4a8e1b27d09"
down_revision: str | Sequence[str] | None = "74e9423d53e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOW = sa.text("(CURRENT_TIMESTAMP)")


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("submissions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("access_token", sa.String(length=128), nullable=True))
        batch_op.create_index(
            batch_op.f("ix_submissions_access_token"),
            ["access_token"],
            unique=True,
        )

    op.create_table(
        "rubric_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("task_version", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "ready",
                "needs_manual_review",
                "failed",
                name="rubricjobstatus",
                native_enum=False,
                length=32,
                create_constraint=True,
            ),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", "task_version", name="uq_rubric_jobs_task_version"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("rubric_jobs")
    with op.batch_alter_table("submissions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_submissions_access_token"))
        batch_op.drop_column("access_token")
