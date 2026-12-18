"""Stage orchestration. No database imports.

The submission service owns HTTP and ORM. It maps a task row to
``TaskGradingInput`` (with the cached ``Rubric`` already loaded) and passes a
``GradingCache`` adapter. This function:

1. Raises ``ValueError`` if ``task.rubric`` is missing.
2. ``normalize_submission`` with the fast model.
3. ``normalized_submission_hash``. On a cache hit for this rubric revision,
   return the stored report.
4. ``grade_deterministic``, then ``grade_logic``, then ``arbitrate``.
5. ``cache.put`` the report. A duplicate key keeps the existing row.

``NormalizationFailed`` propagates. The submission job turns that into
``needs_manual_review`` and does not cache an empty extraction. Any
``needs_manual_review`` flag from 3A or 3B is kept on the report.

Do not send ``student_name`` to any model. Do not build a new rubric here.
Open a DB session only inside the cache adapter, never across the awaits above.
"""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.config import get_settings
from app.grading.arbiter import arbitrate
from app.grading.contracts import DeterministicResult, FinalReport, StepStatus, TaskGradingInput
from app.grading.deterministic import grade_deterministic
from app.grading.hashing import normalized_submission_hash
from app.grading.logic_grader import grade_logic
from app.grading.normalizer import normalize_submission
from app.llm.base import LLMProvider, ModelRole


class GradingCache(Protocol):
    """Lookup stored reports by task version, rubric revision, and submission hash."""

    def get(
        self,
        *,
        task_id: UUID,
        task_version: int,
        rubric_revision: int,
        normalized_hash: str,
    ) -> FinalReport | None:
        """Return a stored report, or None on a miss."""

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


@dataclass(frozen=True)
class PipelineResult:
    """Graded report plus the cache key the submission row should store."""

    report: FinalReport
    normalized_hash: str


async def run_pipeline(
    *,
    provider: LLMProvider,
    task: TaskGradingInput,
    submission_text: str,
    cache: GradingCache | None = None,
) -> PipelineResult:
    """Normalize, reuse a cached report when possible, otherwise grade and store it.

    ``cache=None`` always grades and does not persist (tests). The fast and
    strong model ids come from ``Settings.model_name``. A cache hit skips
    deterministic grading, the logic grader, and the arbiter.
    """

    if task.rubric is None:
        raise ValueError("task.rubric is required")

    settings = get_settings()
    fast_model = settings.model_name(ModelRole.FAST)
    strong_model = settings.model_name(ModelRole.STRONG)
    normalized = await normalize_submission(
        provider=provider,
        student_text=submission_text,
        rubric=task.rubric,
        model=fast_model,
    )
    digest = normalized_submission_hash(normalized)
    if cache is not None:
        cached = cache.get(
            task_id=task.task_id,
            task_version=task.version,
            rubric_revision=task.rubric_revision,
            normalized_hash=digest,
        )
        if cached is not None:
            return PipelineResult(report=cached, normalized_hash=digest)

    deterministic = grade_deterministic(
        rubric=task.rubric,
        normalized=normalized,
        tolerance_abs=task.tolerance_abs,
        tolerance_rel=task.tolerance_rel,
        ecf_policy=task.ecf_policy,
    )
    logic = await grade_logic(
        provider=provider,
        student_text=submission_text,
        rubric=task.rubric,
        normalized=normalized,
        model=strong_model,
    )
    report = await arbitrate(
        provider=provider,
        rubric=task.rubric,
        deterministic=deterministic,
        logic=logic,
        grading_mode=task.grading_mode,
        model=strong_model,
        score_decimals=task.score_decimals,
    )
    manual = _stage_needs_review(deterministic, logic.needs_manual_review)
    if manual and not report.needs_manual_review:
        report = report.model_copy(update={"needs_manual_review": True})
    if cache is not None:
        cache.put(
            task_id=task.task_id,
            task_version=task.version,
            rubric_revision=task.rubric_revision,
            normalized_hash=digest,
            report=report,
        )
        stored = cache.get(
            task_id=task.task_id,
            task_version=task.version,
            rubric_revision=task.rubric_revision,
            normalized_hash=digest,
        )
        if stored is not None:
            report = stored
    return PipelineResult(report=report, normalized_hash=digest)


def _stage_needs_review(deterministic: DeterministicResult, logic_flag: bool) -> bool:
    if logic_flag:
        return True
    return any(row.status is StepStatus.NEEDS_MANUAL_REVIEW for row in deterministic.checkpoints)
