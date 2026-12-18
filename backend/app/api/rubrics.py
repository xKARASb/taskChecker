"""Teacher rubric status, edits, and approval for the current task version."""

from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_teacher
from app.api.grading_jobs import grade_submission
from app.api.rubric_hook import schedule_rubric_build
from app.api.schemas import RubricStatusOut
from app.db.models import Rubric as RubricRow
from app.db.models import RubricJob, RubricJobStatus, Submission, Task, Teacher
from app.db.rubric_store import find_rubric
from app.db.session import get_db
from app.grading.contracts import Rubric, SubmissionStatus
from app.grading.rubric_validation import RubricIssue, validate_teacher_rubric

router = APIRouter(prefix="/api/tasks", tags=["rubrics"])

_APPROVABLE = {RubricJobStatus.READY.value, RubricJobStatus.NEEDS_MANUAL_REVIEW.value}


def _owned_task(db: Session, teacher: Teacher, task_id: UUID) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.teacher_id != teacher.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


def _job(db: Session, task: Task) -> RubricJob | None:
    return db.scalar(
        select(RubricJob).where(
            RubricJob.task_id == task.id,
            RubricJob.task_version == task.version,
        )
    )


def _approval(row: RubricRow | None, job: RubricJob | None) -> dict[str, Any]:
    if row is not None:
        return {
            "approved": row.approved,
            "approved_at": row.approved_at,
            "edited": row.edited,
            "rubric_revision": row.rubric_revision,
        }
    return {
        "approved": False,
        "approved_at": None,
        "edited": False,
        "rubric_revision": job.rubric_revision if job is not None else 0,
    }


def _status(db: Session, task: Task) -> RubricStatusOut:
    row = find_rubric(db, task.id, task.version)
    job = _job(db, task)
    approval = _approval(row, job)
    if row is not None:
        rubric = Rubric.model_validate(row.body)
        if job is not None and job.status is RubricJobStatus.NEEDS_MANUAL_REVIEW:
            return RubricStatusOut(
                task_version=task.version,
                status=job.status.value,
                rubric=rubric,
                error=job.error,
                **approval,
            )
        return RubricStatusOut(
            task_version=task.version,
            status=RubricJobStatus.READY.value,
            rubric=rubric,
            error=None,
            **approval,
        )
    if job is None:
        return RubricStatusOut(
            task_version=task.version,
            status=RubricJobStatus.PENDING.value,
            rubric=None,
            error=None,
            **approval,
        )
    return RubricStatusOut(
        task_version=task.version,
        status=job.status.value,
        rubric=None,
        error=job.error,
        **approval,
    )


def _can_approve(view: RubricStatusOut) -> bool:
    return view.rubric is not None and view.status in _APPROVABLE


def _issue_response(issues: list[RubricIssue]) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"errors": [{"path": issue.path, "message": issue.message} for issue in issues]},
    )


def _mark_job_ready(db: Session, task: Task, revision: int) -> None:
    job = _job(db, task)
    if job is None:
        db.add(
            RubricJob(
                task_id=task.id,
                task_version=task.version,
                status=RubricJobStatus.READY,
                error=None,
                rubric_revision=revision,
            )
        )
        return
    job.status = RubricJobStatus.READY
    job.error = None
    job.rubric_revision = revision


@router.get("/{task_id}/rubric", response_model=RubricStatusOut)
def get_rubric(
    task_id: UUID,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> RubricStatusOut:
    """Current version's rubric, or pending / failed / needs_manual_review."""

    return _status(db, _owned_task(db, teacher, task_id))


@router.put("/{task_id}/rubric", response_model=RubricStatusOut)
def update_rubric(
    task_id: UUID,
    body: Annotated[Any, Body()],
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> RubricStatusOut | JSONResponse:
    """Store a teacher-edited rubric. Does not call the model.

    A valid body is unapproved, marked edited, and its revision increases by one.
    Post-validation failures are 422 ``{errors: [{path, message}]}``.
    """

    task = _owned_task(db, teacher, task_id)
    if not isinstance(body, dict):
        return _issue_response([RubricIssue("rubric", "body must be a JSON object")])
    issues: list[RubricIssue] = []
    for key in sorted(set(body) - {"rubric"}):
        issues.append(RubricIssue(str(key), "unknown field"))
    if "rubric" not in body:
        issues.append(RubricIssue("rubric", "rubric is required"))
        return _issue_response(issues)
    issues.extend(validate_teacher_rubric(body["rubric"], task_max_score=task.max_score))
    if issues:
        return _issue_response(issues)
    rubric = Rubric.model_validate(body["rubric"])
    row = find_rubric(db, task.id, task.version)
    job = _job(db, task)
    current = row.rubric_revision if row is not None else (job.rubric_revision if job else 0)
    revision = current + 1
    payload = rubric.model_dump(mode="json")
    if row is None:
        row = RubricRow(
            task_id=task.id,
            task_version=task.version,
            body=payload,
            approved=False,
            approved_at=None,
            edited=True,
            rubric_revision=revision,
        )
        db.add(row)
    else:
        row.body = payload
        row.approved = False
        row.approved_at = None
        row.edited = True
        row.rubric_revision = revision
    _mark_job_ready(db, task, revision)
    db.commit()
    return _status(db, task)


@router.post(
    "/{task_id}/rubric/rebuild",
    response_model=RubricStatusOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def rebuild_rubric(
    task_id: UUID,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> RubricStatusOut:
    """Drop the cached rubric for this version and build an unapproved draft."""

    task = _owned_task(db, teacher, task_id)
    row = find_rubric(db, task.id, task.version)
    job = _job(db, task)
    if row is not None:
        revision = row.rubric_revision + 1
        db.delete(row)
        db.commit()
    else:
        revision = job.rubric_revision if job is not None else 1
    schedule_rubric_build(
        task_id=task.id,
        task_version=task.version,
        background_tasks=background_tasks,
        rubric_revision=revision,
    )
    db.expire_all()
    return _status(db, task)


@router.post("/{task_id}/rubric/approve", response_model=RubricStatusOut)
def approve_rubric(
    task_id: UUID,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> RubricStatusOut:
    """Approve the current draft and grade every queued submission for the task.

    409 unless the status is ready, or needs_manual_review with a rubric body.
    """

    task = _owned_task(db, teacher, task_id)
    view = _status(db, task)
    if not _can_approve(view):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Rubric cannot be approved until it is ready",
        )
    row = find_rubric(db, task.id, task.version)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Rubric cannot be approved until it is ready",
        )
    row.approved = True
    row.approved_at = datetime.now(UTC)
    queued = db.scalars(
        select(Submission).where(
            Submission.task_id == task.id,
            Submission.status == SubmissionStatus.PENDING,
        )
    ).all()
    queued_ids = [item.id for item in queued]
    db.commit()
    for submission_id in queued_ids:
        background_tasks.add_task(grade_submission, submission_id)
    return _status(db, task)
