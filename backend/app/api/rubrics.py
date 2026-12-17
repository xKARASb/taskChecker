"""Teacher rubric status for the current task version."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_teacher
from app.api.rubric_hook import schedule_rubric_build
from app.api.schemas import RubricStatusOut
from app.db.models import Rubric as RubricRow
from app.db.models import RubricJob, RubricJobStatus, Task, Teacher
from app.db.session import get_db
from app.grading.contracts import Rubric

router = APIRouter(prefix="/api/tasks", tags=["rubrics"])


def _owned_task(db: Session, teacher: Teacher, task_id: UUID) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.teacher_id != teacher.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


def _status(db: Session, task: Task) -> RubricStatusOut:
    row = db.scalar(
        select(RubricRow).where(
            RubricRow.task_id == task.id,
            RubricRow.task_version == task.version,
        )
    )
    if row is not None:
        return RubricStatusOut(
            task_version=task.version,
            status=RubricJobStatus.READY.value,
            rubric=Rubric.model_validate(row.body),
            error=None,
        )
    job = db.scalar(
        select(RubricJob).where(
            RubricJob.task_id == task.id,
            RubricJob.task_version == task.version,
        )
    )
    if job is None:
        return RubricStatusOut(
            task_version=task.version,
            status=RubricJobStatus.PENDING.value,
            rubric=None,
            error=None,
        )
    return RubricStatusOut(
        task_version=task.version,
        status=job.status.value,
        rubric=None,
        error=job.error,
    )


@router.get("/{task_id}/rubric", response_model=RubricStatusOut)
def get_rubric(
    task_id: UUID,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> RubricStatusOut:
    """Current version's rubric, or pending / failed / needs_manual_review."""

    return _status(db, _owned_task(db, teacher, task_id))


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
    """Drop the cached rubric for this version and build it again."""

    task = _owned_task(db, teacher, task_id)
    row = db.scalar(
        select(RubricRow).where(
            RubricRow.task_id == task.id,
            RubricRow.task_version == task.version,
        )
    )
    if row is not None:
        db.delete(row)
        db.commit()
    schedule_rubric_build(
        task_id=task.id,
        task_version=task.version,
        background_tasks=background_tasks,
    )
    db.expire_all()
    return _status(db, task)
