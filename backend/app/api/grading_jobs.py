"""Background rubric builds and submission grading.

Sessions open only around reads and writes. LLM calls sit between them.
Exceptions are stored on the rubric job or the submission and are not raised
to the request that scheduled the work.
"""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.grading_cache import SqlGradingCache, result_id
from app.db.models import GradingResult, RubricJob, RubricJobStatus, Submission, Task
from app.db.models import Rubric as RubricRow
from app.db.rubric_store import find_rubric, get_or_build_rubric
from app.grading.contracts import Rubric, SubmissionStatus, TaskGradingInput
from app.grading.normalizer import NormalizationFailed
from app.grading.pipeline import run_pipeline
from app.llm.base import LLMProvider, ModelRole

logger = logging.getLogger(__name__)

_ERROR_LIMIT = 500


def session_factory() -> sessionmaker[Session]:
    """The app's session factory, resolved at call time so tests can patch it."""

    from app.db.session import get_sessionmaker

    return get_sessionmaker()


def grading_provider() -> LLMProvider:
    """Shared GigaChat or mock provider."""

    from app.llm.factory import shared_llm_provider

    return shared_llm_provider()


def remember_rubric_job(
    *,
    task_id: UUID,
    task_version: int,
    status: RubricJobStatus,
    error: str | None,
    rubric_revision: int | None = None,
) -> None:
    """Insert or update the job row. A missing task is ignored.

    ``rubric_revision`` is the draft this build will store. Omit it to keep the
    revision already on the job.
    """

    try:
        _upsert_job(session_factory(), task_id, task_version, status, error, rubric_revision)
    except IntegrityError:
        logger.info("rubric job skipped; task %s is not in this database", task_id)
    except Exception:
        logger.exception("rubric job was not stored for %s v%s", task_id, task_version)


async def run_rubric_build(task_id: UUID, task_version: int) -> None:
    """Load the task and call ``get_or_build_rubric``. Never raises."""

    try:
        await _run_rubric_build(task_id, task_version)
    except Exception as exc:
        logger.exception("rubric build failed for %s v%s", task_id, task_version)
        remember_rubric_job(
            task_id=task_id,
            task_version=task_version,
            status=RubricJobStatus.FAILED,
            error=_error_text(exc),
        )


async def grade_submission(submission_id: UUID) -> None:
    """Grade one queued submission. Never raises."""

    try:
        await _grade_submission(submission_id)
    except Exception:
        logger.exception("grading failed for submission %s", submission_id)
        _set_submission(
            submission_id,
            status=SubmissionStatus.FAILED,
            normalized_hash=None,
            grading_result_id=None,
        )


async def _run_rubric_build(task_id: UUID, task_version: int) -> None:
    factory = session_factory()
    with factory() as session:
        task = session.get(Task, task_id)
        if task is None or task.version != task_version:
            return
        job = _find_job(session, task_id, task_version)
        revision = job.rubric_revision if job is not None else 1
        text = task.text
        reference = task.reference_solution
        max_score = task.max_score
        guidelines = task.guidelines
    settings = get_settings()
    result = await get_or_build_rubric(
        factory,
        task_id=task_id,
        task_version=task_version,
        provider=grading_provider(),
        model=settings.model_name(ModelRole.STRONG),
        task_text=text,
        reference_solution=reference,
        max_score=max_score,
        guidelines=guidelines,
        rubric_revision=revision,
    )
    if result.rubric is None or result.needs_manual_review:
        if _stored_rubric(factory, task_id, task_version) is not None:
            remember_rubric_job(
                task_id=task_id,
                task_version=task_version,
                status=RubricJobStatus.READY,
                error=None,
            )
            return
        remember_rubric_job(
            task_id=task_id,
            task_version=task_version,
            status=RubricJobStatus.NEEDS_MANUAL_REVIEW,
            error=result.error,
        )
        return
    remember_rubric_job(
        task_id=task_id,
        task_version=task_version,
        status=RubricJobStatus.READY,
        error=None,
    )


async def _grade_submission(submission_id: UUID) -> None:
    factory = session_factory()
    with factory() as session:
        submission = session.get(Submission, submission_id)
        if submission is None:
            return
        if submission.status not in {SubmissionStatus.PENDING, SubmissionStatus.GRADING}:
            return
        task = session.get(Task, submission.task_id)
        if task is None:
            return
        rubric_row = find_rubric(session, task.id, task.version)
        if rubric_row is None or not rubric_row.approved:
            if submission.status is not SubmissionStatus.PENDING:
                submission.status = SubmissionStatus.PENDING
                session.commit()
            return
        revision = rubric_row.rubric_revision
        try:
            rubric = Rubric.model_validate(rubric_row.body)
        except Exception:
            submission.status = SubmissionStatus.FAILED
            session.commit()
            return
        submission.status = SubmissionStatus.GRADING
        session.commit()
        student_text = submission.text
        task_id = task.id
        version = task.version
        fields = _task_fields(task)
    reused = _reuse_identical(factory, task_id, version, revision, student_text, submission_id)
    if reused is not None and _revision_still_approved(factory, task_id, version, revision):
        _set_submission(
            submission_id,
            status=reused[0],
            normalized_hash=reused[1],
            grading_result_id=reused[2],
        )
        return
    provider = grading_provider()
    grading_input = TaskGradingInput(
        task_id=task_id,
        version=version,
        text=fields["text"],
        reference_solution=fields["reference_solution"],
        max_score=fields["max_score"],
        guidelines=fields["guidelines"],
        grading_mode=fields["grading_mode"],
        tolerance_abs=fields["tolerance_abs"],
        tolerance_rel=fields["tolerance_rel"],
        ecf_policy=fields["ecf_policy"],
        score_decimals=fields["score_decimals"],
        rubric=rubric,
        rubric_revision=revision,
    )
    try:
        outcome = await run_pipeline(
            provider=provider,
            task=grading_input,
            submission_text=student_text,
            cache=SqlGradingCache(factory),
        )
    except NormalizationFailed:
        if not _revision_still_approved(factory, task_id, version, revision):
            _set_submission(
                submission_id,
                status=SubmissionStatus.PENDING,
                normalized_hash=None,
                grading_result_id=None,
                clear_grade=True,
            )
            return
        _set_submission(
            submission_id,
            status=SubmissionStatus.NEEDS_MANUAL_REVIEW,
            normalized_hash=None,
            grading_result_id=None,
        )
        return
    if not _revision_still_approved(factory, task_id, version, revision):
        _set_submission(
            submission_id,
            status=SubmissionStatus.PENDING,
            normalized_hash=None,
            grading_result_id=None,
            clear_grade=True,
        )
        return
    stored_id = result_id(
        factory,
        task_id=task_id,
        task_version=version,
        rubric_revision=revision,
        normalized_hash=outcome.normalized_hash,
    )
    status = (
        SubmissionStatus.NEEDS_MANUAL_REVIEW
        if outcome.report.needs_manual_review
        else SubmissionStatus.GRADED
    )
    _set_submission(
        submission_id,
        status=status,
        normalized_hash=outcome.normalized_hash,
        grading_result_id=stored_id,
    )


def _task_fields(task: Task) -> dict[str, object]:
    return {
        "text": task.text,
        "reference_solution": task.reference_solution,
        "max_score": task.max_score,
        "guidelines": task.guidelines,
        "grading_mode": task.grading_mode,
        "tolerance_abs": task.tolerance_abs,
        "tolerance_rel": task.tolerance_rel,
        "ecf_policy": task.ecf_policy,
        "score_decimals": task.score_decimals,
    }


def _reuse_identical(
    factory: sessionmaker[Session],
    task_id: UUID,
    task_version: int,
    rubric_revision: int,
    text: str,
    submission_id: UUID,
) -> tuple[SubmissionStatus, str, UUID] | None:
    """Same text already graded for this rubric revision: reuse the report, no LLM."""

    with factory() as session:
        previous = session.scalar(
            select(Submission)
            .join(GradingResult, Submission.grading_result_id == GradingResult.id)
            .where(
                Submission.task_id == task_id,
                Submission.text == text,
                Submission.id != submission_id,
                GradingResult.task_version == task_version,
                GradingResult.rubric_revision == rubric_revision,
            )
            .order_by(Submission.created_at.asc())
            .limit(1)
        )
        if previous is None or previous.grading_result is None or previous.normalized_hash is None:
            return None
        report_flag = previous.grading_result.needs_manual_review
        status = (
            SubmissionStatus.NEEDS_MANUAL_REVIEW if report_flag else SubmissionStatus.GRADED
        )
        return status, previous.normalized_hash, previous.grading_result.id


def _set_submission(
    submission_id: UUID,
    *,
    status: SubmissionStatus,
    normalized_hash: str | None,
    grading_result_id: UUID | None,
    clear_grade: bool = False,
) -> None:
    factory = session_factory()
    with factory() as session:
        submission = session.get(Submission, submission_id)
        if submission is None:
            return
        submission.status = status
        if clear_grade:
            submission.normalized_hash = None
            submission.grading_result_id = None
        else:
            if normalized_hash is not None:
                submission.normalized_hash = normalized_hash
            if grading_result_id is not None:
                submission.grading_result_id = grading_result_id
        session.commit()


def _stored_rubric(
    factory: sessionmaker[Session], task_id: UUID, task_version: int
) -> RubricRow | None:
    with factory() as session:
        return find_rubric(session, task_id, task_version)


def _revision_still_approved(
    factory: sessionmaker[Session],
    task_id: UUID,
    task_version: int,
    rubric_revision: int,
) -> bool:
    row = _stored_rubric(factory, task_id, task_version)
    return row is not None and row.approved and row.rubric_revision == rubric_revision


def _upsert_job(
    factory: sessionmaker[Session],
    task_id: UUID,
    task_version: int,
    status: RubricJobStatus,
    error: str | None,
    rubric_revision: int | None,
) -> None:
    with factory() as session:
        job = _find_job(session, task_id, task_version)
        if job is None:
            session.add(
                RubricJob(
                    task_id=task_id,
                    task_version=task_version,
                    status=status,
                    error=_clip(error),
                    rubric_revision=1 if rubric_revision is None else rubric_revision,
                )
            )
        else:
            job.status = status
            job.error = _clip(error)
            if rubric_revision is not None:
                job.rubric_revision = rubric_revision
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raced = _find_job(session, task_id, task_version)
            if raced is None:
                raise
            raced.status = status
            raced.error = _clip(error)
            if rubric_revision is not None:
                raced.rubric_revision = rubric_revision
            session.commit()


def _find_job(session: Session, task_id: UUID, task_version: int) -> RubricJob | None:
    return session.scalar(
        select(RubricJob).where(
            RubricJob.task_id == task_id,
            RubricJob.task_version == task_version,
        )
    )


def _clip(error: str | None) -> str | None:
    if error is None:
        return None
    text = error.strip()
    if not text:
        return None
    return text[:_ERROR_LIMIT]


def _error_text(exc: BaseException) -> str:
    return _clip(str(exc)) or exc.__class__.__name__
