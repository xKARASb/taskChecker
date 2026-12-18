"""Student submissions and the teacher's view of them.

Grading runs in a background task. The student polls with the access token
returned at create time. Public statuses are queued, processing, done,
needs_manual_review, and failed.
"""

import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_teacher
from app.api.grading_jobs import grade_submission
from app.api.schemas import (
    CriterionOut,
    RegradeAccepted,
    StudentSubmissionOut,
    SubmissionCreate,
    SubmissionQueued,
    TeacherSubmissionListItem,
    TeacherSubmissionOut,
)
from app.db.models import Submission, Task, Teacher
from app.db.rubric_store import find_rubric
from app.db.session import get_db
from app.grading.contracts import ErrorKind, FinalReport, SubmissionStatus

router = APIRouter(prefix="/api", tags=["submissions"])
public_router = APIRouter(prefix="/public/tasks", tags=["public"])
student_router = APIRouter(prefix="/public/submissions", tags=["public"])

_PUBLIC_STATUS = {
    SubmissionStatus.PENDING: "queued",
    SubmissionStatus.GRADING: "processing",
    SubmissionStatus.GRADED: "done",
    SubmissionStatus.NEEDS_MANUAL_REVIEW: "needs_manual_review",
    SubmissionStatus.FAILED: "failed",
}

# Student-facing string. The enum value stays on the report; this text is Russian.
_ERROR_KIND_RU = {
    ErrorKind.METHOD: "Ошибка: метод.",
    ErrorKind.FORMULA: "Ошибка: формула.",
    ErrorKind.ARITHMETIC: "Ошибка: арифметика.",
    ErrorKind.ECONOMIC_CONCLUSION: "Ошибка: экономический вывод.",
}


def _public_status(value: SubmissionStatus) -> str:
    return _PUBLIC_STATUS[value]


def _owned_task(db: Session, teacher: Teacher, task_id: UUID) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.teacher_id != teacher.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


def _report(submission: Submission) -> FinalReport | None:
    if submission.grading_result is None:
        return None
    return FinalReport.model_validate(submission.grading_result.report)


def _feedback_text(report: FinalReport | None) -> str | None:
    if report is None:
        return None
    lines: list[str] = []
    for item in report.feedback:
        parts: list[str] = []
        if item.what_is_right.strip():
            parts.append(item.what_is_right.strip())
        kind = _ERROR_KIND_RU.get(item.error_kind)
        if kind:
            parts.append(kind)
        if item.where.strip():
            parts.append(item.where.strip())
        if item.review_topic.strip():
            parts.append(item.review_topic.strip())
        line = " ".join(parts)
        if line:
            lines.append(line)
    if not lines:
        return None
    return "\n".join(lines)


def _criteria(report: FinalReport | None) -> list[CriterionOut] | None:
    if report is None:
        return None
    return [
        CriterionOut(
            title=item.title,
            score=item.score,
            max_score=item.max_score,
            status=item.status,
        )
        for item in report.breakdown
    ]


def _score(submission: Submission) -> float | None:
    if submission.grading_result is None:
        return None
    return submission.grading_result.final_score


def _rubric_approved(db: Session, task: Task) -> bool:
    row = find_rubric(db, task.id, task.version)
    return row is not None and row.approved


def _waiting(submission: Submission, approved: bool) -> bool:
    return submission.status is SubmissionStatus.PENDING and not approved


def _student_view(submission: Submission, task: Task, *, approved: bool) -> StudentSubmissionOut:
    report = _report(submission)
    show = submission.status in {SubmissionStatus.GRADED, SubmissionStatus.NEEDS_MANUAL_REVIEW}
    visible = report if show else None
    return StudentSubmissionOut(
        id=submission.id,
        status=_public_status(submission.status),
        score=_score(submission) if show else None,
        max_score=task.max_score,
        feedback=_feedback_text(visible),
        criteria=_criteria(visible),
        waiting_for_rubric=_waiting(submission, approved),
    )


def _teacher_view(submission: Submission, task: Task) -> TeacherSubmissionOut:
    report = _report(submission)
    manual = submission.status in {
        SubmissionStatus.NEEDS_MANUAL_REVIEW,
        SubmissionStatus.FAILED,
    } or (report.needs_manual_review if report is not None else False)
    return TeacherSubmissionOut(
        id=submission.id,
        student_name=submission.student_name,
        text=submission.text,
        status=_public_status(submission.status),
        created_at=submission.created_at,
        score=_score(submission),
        max_score=task.max_score,
        report=None if report is None else report.model_dump(mode="json"),
        feedback=_feedback_text(report),
        needs_manual_review=manual,
    )


@public_router.post(
    "/{share_token}/submissions",
    response_model=SubmissionQueued,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_submission(
    share_token: str,
    body: SubmissionCreate,
    db: Annotated[Session, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> SubmissionQueued:
    """Accept a solution and grade it in the background. No teacher login."""

    task = db.scalar(select(Task).where(Task.share_token == share_token))
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    submission = Submission(
        task_id=task.id,
        student_name=body.student_name,
        text=body.text,
        status=SubmissionStatus.PENDING,
        access_token=secrets.token_urlsafe(32),
    )
    db.add(submission)
    db.commit()
    db.refresh(submission)
    if _rubric_approved(db, task):
        background_tasks.add_task(grade_submission, submission.id)
    return SubmissionQueued(id=submission.id, access_token=submission.access_token or "")


@student_router.get("/{submission_id}", response_model=StudentSubmissionOut)
def get_student_submission(
    submission_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    access_token: Annotated[str, Query()],
) -> StudentSubmissionOut:
    """Student-safe status. A wrong token is the same as a missing submission."""

    submission = db.get(Submission, submission_id)
    if submission is None or not submission.access_token or not secrets.compare_digest(
        submission.access_token, access_token
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    task = db.get(Task, submission.task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    approved = _rubric_approved(db, task)
    return _student_view(submission, task, approved=approved)


@router.get("/tasks/{task_id}/submissions", response_model=list[TeacherSubmissionListItem])
def list_task_submissions(
    task_id: UUID,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TeacherSubmissionListItem]:
    """Submissions for a task the caller owns, newest first."""

    task = _owned_task(db, teacher, task_id)
    approved = _rubric_approved(db, task)
    rows = db.scalars(
        select(Submission)
        .where(Submission.task_id == task.id)
        .order_by(Submission.created_at.desc(), Submission.id.desc())
    ).all()
    return [
        TeacherSubmissionListItem(
            id=row.id,
            student_name=row.student_name,
            created_at=row.created_at,
            status=_public_status(row.status),
            score=_score(row),
            max_score=task.max_score,
            waiting_for_rubric=_waiting(row, approved),
        )
        for row in rows
    ]


@router.get("/submissions/{submission_id}", response_model=TeacherSubmissionOut)
def get_teacher_submission(
    submission_id: UUID,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
) -> TeacherSubmissionOut:
    """Full report for a submission on the caller's task."""

    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    task = _owned_task(db, teacher, submission.task_id)
    return _teacher_view(submission, task)


@router.post(
    "/submissions/{submission_id}/regrade",
    response_model=RegradeAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
def regrade_submission(
    submission_id: UUID,
    teacher: Annotated[Teacher, Depends(get_current_teacher)],
    db: Annotated[Session, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> RegradeAccepted:
    """Queue the submission again. Grading starts only when the rubric is approved."""

    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    task = _owned_task(db, teacher, submission.task_id)
    submission.status = SubmissionStatus.PENDING
    submission.normalized_hash = None
    submission.grading_result_id = None
    db.commit()
    if _rubric_approved(db, task):
        background_tasks.add_task(grade_submission, submission.id)
    return RegradeAccepted(id=submission.id, status="queued")
