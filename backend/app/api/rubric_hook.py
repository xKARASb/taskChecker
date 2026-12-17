"""Trigger site for Stage 1 rubric building.

``schedule_rubric_build`` is called after a task is created and after an update
that bumps ``version``. It does not build a rubric. The agent is still a stub.
"""

from uuid import UUID


def schedule_rubric_build(*, task_id: UUID, task_version: int) -> None:
    """Queue a rubric for this task version.

    TODO: call ``app.grading.rubric_builder.build_rubric`` (it will use
    ``app.llm.structured.complete_structured``) with the task text, reference
    solution, max score, and guidelines, then insert a ``rubrics`` row for
    ``(task_id, task_version)``. Do not run it per submission. This function
    stays a no-op until that agent is implemented, so create and update remain
    usable without an LLM.
    """

    del task_id, task_version
