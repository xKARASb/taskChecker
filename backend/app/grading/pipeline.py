"""Stage orchestration. No database imports.

The submission service owns HTTP and ORM. It maps a task row to
``TaskGradingInput`` (with the cached ``Rubric`` already loaded) and passes a
``GradingCache`` adapter. This function:

1. Raises ``ValueError`` if ``task.rubric`` is missing.
2. ``normalize_submission`` with the fast model.
3. ``normalized_submission_hash``. On a cache hit, return the stored report.
4. ``grade_deterministic``, then ``grade_logic``, then ``arbitrate``.
5. ``cache.put`` the report. A duplicate key keeps the existing row.

Do not send ``student_name`` to any model. Do not build a new rubric here.
Open a DB session only inside the cache adapter, never across the awaits above.
"""

from typing import Protocol
from uuid import UUID

from app.grading.contracts import FinalReport, TaskGradingInput
from app.llm.base import LLMProvider


class GradingCache(Protocol):
    """Lookup stored reports by task version and normalized-submission hash."""

    def get(self, *, task_id: UUID, task_version: int, normalized_hash: str) -> FinalReport | None:
        """Return a stored report, or None on a miss."""

    def put(
        self,
        *,
        task_id: UUID,
        task_version: int,
        normalized_hash: str,
        report: FinalReport,
    ) -> None:
        """Insert the report. If the cache key already exists, keep the stored row."""


async def run_pipeline(
    *,
    provider: LLMProvider,
    task: TaskGradingInput,
    submission_text: str,
    cache: GradingCache | None = None,
) -> FinalReport:
    """Normalize, reuse a cached report when possible, otherwise grade and store it.

    ``cache=None`` always grades and does not persist (tests). The fast and
    strong model ids come from ``Settings.model_name``.
    """

    raise NotImplementedError("run_pipeline")
