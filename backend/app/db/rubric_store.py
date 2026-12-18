"""Load or build the rubric for one task version.

The ``rubrics`` row is the cache. A hit returns the stored document and does
not call the model. A miss calls ``build_rubric`` and inserts the body. Failed
builds are not stored, so a later save of the same version can try again.
Sessions stay around the read and the insert only, never across the model call.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Rubric as RubricRow
from app.grading.contracts import Rubric
from app.grading.rubric_builder import RubricBuildResult, build_rubric
from app.llm.base import LLMProvider


async def get_or_build_rubric(
    session_factory: sessionmaker[Session],
    *,
    task_id: UUID,
    task_version: int,
    provider: LLMProvider,
    model: str,
    task_text: str,
    reference_solution: str,
    max_score: float,
    guidelines: str | None = None,
    rubric_revision: int = 1,
) -> RubricBuildResult:
    """Return the rubric for ``(task_id, task_version)``, building it at most once.

    When a row already exists, the provider is not called. When the builder
    flags ``needs_manual_review``, no row is written. If another writer inserts
    the same key first, the stored row is kept.
    """

    stored = _load(session_factory, task_id, task_version)
    if stored is not None:
        return RubricBuildResult(rubric=stored, needs_manual_review=False)
    built = await build_rubric(
        provider=provider,
        task_text=task_text,
        reference_solution=reference_solution,
        max_score=max_score,
        guidelines=guidelines,
        model=model,
    )
    if built.rubric is None:
        return built
    saved = _save(session_factory, task_id, task_version, built.rubric, rubric_revision)
    return RubricBuildResult(rubric=saved, needs_manual_review=False)


def _load(
    session_factory: sessionmaker[Session],
    task_id: UUID,
    task_version: int,
) -> Rubric | None:
    with session_factory() as session:
        row = _find(session, task_id, task_version)
        if row is None:
            return None
        return Rubric.model_validate(row.body)


def find_rubric(session: Session, task_id: UUID, task_version: int) -> RubricRow | None:
    """The stored rubric for this task version, if a build or a teacher edit saved one."""

    return _find(session, task_id, task_version)


def _save(
    session_factory: sessionmaker[Session],
    task_id: UUID,
    task_version: int,
    rubric: Rubric,
    rubric_revision: int,
) -> Rubric:
    with session_factory() as session:
        existing = _find(session, task_id, task_version)
        if existing is not None:
            return Rubric.model_validate(existing.body)
        session.add(
            RubricRow(
                task_id=task_id,
                task_version=task_version,
                body=rubric.model_dump(mode="json"),
                approved=False,
                approved_at=None,
                edited=False,
                rubric_revision=rubric_revision,
            )
        )
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raced = _find(session, task_id, task_version)
            if raced is None:
                raise
            return Rubric.model_validate(raced.body)
        return rubric


def _find(session: Session, task_id: UUID, task_version: int) -> RubricRow | None:
    return session.scalar(
        select(RubricRow).where(
            RubricRow.task_id == task_id,
            RubricRow.task_version == task_version,
        )
    )
