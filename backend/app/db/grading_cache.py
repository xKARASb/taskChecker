"""SQL adapter for ``GradingCache``.

Each ``get`` and ``put`` opens its own session and closes it before returning.
Do not hold the session across an LLM call.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import GradingResult
from app.grading.contracts import FinalReport


class SqlGradingCache:
    """Reports keyed by ``(task_id, task_version, rubric_revision, normalized_hash)``."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(
        self,
        *,
        task_id: UUID,
        task_version: int,
        rubric_revision: int,
        normalized_hash: str,
    ) -> FinalReport | None:
        """Return a stored report, or None on a miss."""

        with self._session_factory() as session:
            row = _find(session, task_id, task_version, rubric_revision, normalized_hash)
            if row is None:
                return None
            return FinalReport.model_validate(row.report)

    def put(
        self,
        *,
        task_id: UUID,
        task_version: int,
        rubric_revision: int,
        normalized_hash: str,
        report: FinalReport,
    ) -> None:
        """Insert the report. If the cache key already exists, keep the stored row."""

        with self._session_factory() as session:
            if _find(session, task_id, task_version, rubric_revision, normalized_hash) is not None:
                return
            session.add(
                GradingResult(
                    task_id=task_id,
                    task_version=task_version,
                    rubric_revision=rubric_revision,
                    normalized_hash=normalized_hash,
                    report=report.model_dump(mode="json"),
                    final_score=report.final_score,
                    needs_manual_review=report.needs_manual_review,
                )
            )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()


def result_id(
    session_factory: sessionmaker[Session],
    *,
    task_id: UUID,
    task_version: int,
    rubric_revision: int,
    normalized_hash: str,
) -> UUID | None:
    """Primary key of the cached report, if one is stored."""

    with session_factory() as session:
        row = _find(session, task_id, task_version, rubric_revision, normalized_hash)
        if row is None:
            return None
        return row.id


def _find(
    session: Session,
    task_id: UUID,
    task_version: int,
    rubric_revision: int,
    normalized_hash: str,
) -> GradingResult | None:
    return session.scalar(
        select(GradingResult).where(
            GradingResult.task_id == task_id,
            GradingResult.task_version == task_version,
            GradingResult.rubric_revision == rubric_revision,
            GradingResult.normalized_hash == normalized_hash,
        )
    )
