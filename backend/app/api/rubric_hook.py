"""Trigger site for Stage 1 rubric building.

``schedule_rubric_build`` runs after a task is created and after an update that
bumps ``version``. It records a pending job, then calls ``get_or_build_rubric``
in the background. Do not build a rubric per submission from this hook.
"""

from uuid import UUID

from fastapi import BackgroundTasks

from app.api.grading_jobs import remember_rubric_job, run_rubric_build
from app.db.models import RubricJobStatus


def schedule_rubric_build(
    *,
    task_id: UUID,
    task_version: int,
    background_tasks: BackgroundTasks | None = None,
    rubric_revision: int | None = None,
) -> None:
    """Queue ``get_or_build_rubric`` for this task version.

    The background call uses ``create_llm_provider`` via the shared provider
    (GigaChat when credentials are set, otherwise the mock). A failed build is
    stored on the rubric job and does not raise into the task request.
    """

    remember_rubric_job(
        task_id=task_id,
        task_version=task_version,
        status=RubricJobStatus.PENDING,
        error=None,
        rubric_revision=rubric_revision,
    )
    if background_tasks is not None:
        background_tasks.add_task(run_rubric_build, task_id, task_version)
        return
    import asyncio
    import threading

    threading.Thread(
        target=lambda: asyncio.run(run_rubric_build(task_id, task_version)),
        name=f"rubric-{task_id}-{task_version}",
        daemon=True,
    ).start()
