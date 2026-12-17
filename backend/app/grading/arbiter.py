"""Stage 4. ArbiterFeedbackAgent.

Inputs are the rubric, Stage 3A, and Stage 3B. Do not re-grade from scratch and
do not send the raw submission except where a quote is already on the logic
result. Strong model, temperature in 0.0–0.2.

The report has one breakdown row per checkpoint: combined score, status, and
``cascade=True`` when 3A carried an error forward. ``final_score`` is the sum
of breakdown scores, rounded to ``score_decimals`` (half up). It cannot exceed
``max_score``.

Feedback items say what is right, the ``ErrorKind`` (method, formula,
arithmetic, economic conclusion), where it shows up, and which topic to review.
``grading_mode=practice`` sets ``spoiler_included=False`` and must not contain
the reference solution or the expected final numbers beyond the student's own
work. ``grading_mode=exam`` may include the reference and sets
``spoiler_included=True`` when it does.

If either input has ``needs_manual_review``, keep that flag on the report.

Call ``app.llm.structured.complete_structured`` with ``ModelRole.STRONG`` and
``response_model=FinalReport``. Do not pass the raw submission as
``student_text``.
"""

from app.grading.contracts import DeterministicResult, FinalReport, GradingMode, LogicGrade, Rubric
from app.llm.base import LLMProvider


async def arbitrate(
    *,
    provider: LLMProvider,
    rubric: Rubric,
    deterministic: DeterministicResult,
    logic: LogicGrade,
    grading_mode: GradingMode,
    model: str,
    score_decimals: int = 2,
) -> FinalReport:
    """Merge 3A and 3B into a student-facing report. ``model`` is the strong model id."""

    raise NotImplementedError("arbitrate")
