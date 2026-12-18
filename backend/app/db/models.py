"""ORM models. Table names and columns are the persistence contract.

The Pydantic ``Rubric`` in ``app.grading.contracts`` is a different type from the
``Rubric`` row below. Import the row as ``RubricRow`` at call sites:

    from app.db.models import Rubric as RubricRow
    from app.grading.contracts import Rubric
"""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.grading.contracts import ECFPolicy, GradingMode, SubmissionStatus

PortableJSON = JSON().with_variant(JSONB(), "postgresql")


def _str_enum(enum_cls: type[enum.Enum], length: int) -> Enum:
    return Enum(
        enum_cls,
        native_enum=False,
        length=length,
        create_constraint=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class Teacher(Base):
    """Registered teacher. Students are not users; they only type a name per submission."""

    __tablename__ = "teachers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    tasks: Mapped[list["Task"]] = relationship(back_populates="teacher")


class Task(Base):
    """One economics problem and the settings that grade it.

    ``version`` starts at 1. The task API increments it when ``text``,
    ``reference_solution``, ``max_score``, ``guidelines``, grading mode, tolerance,
    ECF policy, or ``score_decimals`` change. Share token and title changes do not
    bump the version. A new version needs a new rubric row; old submissions keep
    the version they were graded against.
    """

    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    teacher_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("teachers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    reference_solution: Mapped[str] = mapped_column(Text, nullable=False)
    max_score: Mapped[float] = mapped_column(Float, nullable=False)
    guidelines: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    share_token: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    grading_mode: Mapped[GradingMode] = mapped_column(
        _str_enum(GradingMode, 16),
        nullable=False,
        default=GradingMode.PRACTICE,
        server_default=GradingMode.PRACTICE.value,
    )
    tolerance_abs: Mapped[float | None] = mapped_column(
        Float, nullable=True, default=0.01, server_default="0.01"
    )
    tolerance_rel: Mapped[float | None] = mapped_column(
        Float, nullable=True, default=0.01, server_default="0.01"
    )
    ecf_policy: Mapped[ECFPolicy] = mapped_column(
        _str_enum(ECFPolicy, 32),
        nullable=False,
        default=ECFPolicy.FULL_SCORE,
        server_default=ECFPolicy.FULL_SCORE.value,
    )
    score_decimals: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2, server_default="2"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    teacher: Mapped[Teacher] = relationship(back_populates="tasks")
    rubrics: Mapped[list["Rubric"]] = relationship(back_populates="task")
    rubric_jobs: Mapped[list["RubricJob"]] = relationship(back_populates="task")
    submissions: Mapped[list["Submission"]] = relationship(back_populates="task")
    grading_results: Mapped[list["GradingResult"]] = relationship(back_populates="task")


class Rubric(Base):
    """Cached Stage 1 document for one task version. Not recomputed per submission.

    ``approved`` is false until the teacher accepts this draft. ``edited`` is true
    after a teacher PUT. ``rubric_revision`` starts at 1 and increases when the
    body is replaced, so grading cache rows from an older draft are not reused.
    """

    __tablename__ = "rubrics"
    __table_args__ = (UniqueConstraint("task_id", "task_version", name="uq_rubrics_task_version"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    task_version: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    edited: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    rubric_revision: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    task: Mapped[Task] = relationship(back_populates="rubrics")


class RubricJobStatus(enum.StrEnum):
    """Build state for one task version. A ready rubric still lives on ``rubrics``."""

    PENDING = "pending"
    READY = "ready"
    NEEDS_MANUAL_REVIEW = "needs_manual_review"
    FAILED = "failed"


class RubricJob(Base):
    """Latest rubric-build outcome when ``get_or_build_rubric`` did not store a body.

    Successful builds are the ``rubrics`` row. This row remembers pending, failed,
    and needs-manual-review so the teacher API can show them. A later successful
    build updates the status to ready.
    """

    __tablename__ = "rubric_jobs"
    __table_args__ = (
        UniqueConstraint("task_id", "task_version", name="uq_rubric_jobs_task_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    task_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[RubricJobStatus] = mapped_column(
        _str_enum(RubricJobStatus, 32),
        nullable=False,
        default=RubricJobStatus.PENDING,
        server_default=RubricJobStatus.PENDING.value,
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    rubric_revision: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    task: Mapped[Task] = relationship(back_populates="rubric_jobs")


class GradingResult(Base):
    """Cache of a finished report.

    Key: task id + task version + rubric revision + normalized hash. A rubric
    edit bumps ``rubric_revision`` and must not reuse the previous report.
    """

    __tablename__ = "grading_results"
    __table_args__ = (
        UniqueConstraint(
            "task_id",
            "task_version",
            "rubric_revision",
            "normalized_hash",
            name="uq_grading_results_cache",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
    )
    task_version: Mapped[int] = mapped_column(Integer, nullable=False)
    rubric_revision: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    normalized_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    final_score: Mapped[float] = mapped_column(Float, nullable=False)
    needs_manual_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    task: Mapped[Task] = relationship(back_populates="grading_results")
    submissions: Mapped[list["Submission"]] = relationship(back_populates="grading_result")


class Submission(Base):
    """A named student's answer. ``text`` is untrusted and is the quote source of truth."""

    __tablename__ = "submissions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    student_name: Mapped[str] = mapped_column(String(200), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[SubmissionStatus] = mapped_column(
        _str_enum(SubmissionStatus, 32),
        nullable=False,
        default=SubmissionStatus.PENDING,
        server_default=SubmissionStatus.PENDING.value,
    )
    normalized_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    access_token: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    grading_result_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("grading_results.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    task: Mapped[Task] = relationship(back_populates="submissions")
    grading_result: Mapped[GradingResult | None] = relationship(back_populates="submissions")
