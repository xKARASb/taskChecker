"""Teacher task CRUD and the public share-link view.

Submission routes are not here. Rubric building is only the
``schedule_rubric_build`` hook.
"""

import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_teacher
from app.api.rubric_hook import schedule_rubric_build
from app.api.schemas import PublicTaskOut, TaskCreate, TaskOut, TaskUpdate
from app.db.models import Task, Teacher
from app.db.session import get_db

router = APIRouter(prefix="/api/tasks", tags=["tasks"])
public_router = APIRouter(prefix="/public/tasks", tags=["public"])

# Fields whose change means the stored rubric (once built) is stale.
_VERSION_FIELDS = frozenset(
    {
        "text",
        "reference_solution",
        "max_score",
        "guidelines",
        "grading_mode",
        "tolerance_abs",
        "tolerance_rel",
        "ecf_policy",
        "score_decimals",
    }
)
_NULLABLE_UPDATE_FIELDS = frozenset({"guidelines", "tolerance_abs", "tolerance_rel"})


def _owned_task(db: Session, teacher: Teacher, task_id: UUID) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.teacher_id != teacher.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


def _apply_update(task: Task, payload: TaskUpdate) -> bool:
    changes = payload.model_dump(exclude_unset=True)
    version_changed = False
    for key, value in changes.items():
        if value is None and key not in _NULLABLE_UPDATE_FIELDS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{key} cannot be null",
            )
        if key in _VERSION_FIELDS and getattr(task, key) != value:
            version_changed = True
        setattr(task, key, value)
    if version_changed:
        task.version += 1
    return version_changed


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(
    body: TaskCreate,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> Task:
    """Create a task for the signed-in teacher and schedule rubric building."""

    task = Task(
        teacher_id=teacher.id,
        title=body.title,
        text=body.text,
        reference_solution=body.reference_solution,
        max_score=body.max_score,
        guidelines=body.guidelines,
        version=1,
        share_token=secrets.token_urlsafe(32),
        grading_mode=body.grading_mode,
        tolerance_abs=body.tolerance_abs,
        tolerance_rel=body.tolerance_rel,
        ecf_policy=body.ecf_policy,
        score_decimals=body.score_decimals,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    schedule_rubric_build(
        task_id=task.id,
        task_version=task.version,
        background_tasks=background_tasks,
    )
    return task


@router.get("", response_model=list[TaskOut])
def list_tasks(
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> list[Task]:
    """Tasks owned by the signed-in teacher, newest first."""

    return list(
        db.scalars(
            select(Task)
            .where(Task.teacher_id == teacher.id)
            .order_by(Task.created_at.desc(), Task.id.desc())
        ).all()
    )


@router.get("/{task_id}", response_model=TaskOut)
def get_task(
    task_id: UUID,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> Task:
    """One task, including the reference solution. Other teachers get 404."""

    return _owned_task(db, teacher, task_id)


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(
    task_id: UUID,
    body: TaskUpdate,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> Task:
    """Update a task. Grading inputs bump ``version`` and reschedule the rubric."""

    task = _owned_task(db, teacher, task_id)
    version_changed = _apply_update(task, body)
    db.commit()
    db.refresh(task)
    if version_changed:
        schedule_rubric_build(
            task_id=task.id,
            task_version=task.version,
            background_tasks=background_tasks,
        )
    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: UUID,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Delete a task owned by the signed-in teacher."""

    task = _owned_task(db, teacher, task_id)
    db.delete(task)
    db.commit()


@public_router.get("/{share_token}", response_model=PublicTaskOut)
def get_public_task(
    share_token: str,
    db: Annotated[Session, Depends(get_db)],
) -> Task:
    """Student-safe task. Does not return the reference solution or a rubric."""

    task = db.scalar(select(Task).where(Task.share_token == share_token))
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task
