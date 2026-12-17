"""Stage 2. SubmissionNormalizerAgent.

One call per submission on the fast model (``ModelRole.FAST``), temperature
in 0.0–0.2. Wrap ``student_text`` with ``wrap_student_submission`` and pass the
rubric ``entities`` plus checkpoint ids and expected quantities. Do not send
the reference solution.

Unit conversion happens here, not in the deterministic layer. Examples:
``0.25`` and ``25%`` become the same fraction when the canonical unit is a
share; ``тыс. руб.`` and ``руб.`` become one scale. ``quote`` on each claim
must be an exact substring of ``student_text``.

Set ``NormalizedSubmission.content_hash`` from ``normalized_submission_hash``
after validation, or leave it empty and let the pipeline fill it.

Call ``app.llm.structured.complete_structured`` with ``ModelRole.FAST``,
``response_model=NormalizedSubmission``, and the raw submission as
``student_text``.
"""

from app.grading.contracts import NormalizedSubmission, Rubric
from app.llm.base import LLMProvider


async def normalize_submission(
    *,
    provider: LLMProvider,
    student_text: str,
    rubric: Rubric,
    model: str,
) -> NormalizedSubmission:
    """Extract numbers, formulas, and quoted claims. ``model`` is the fast model id."""

    raise NotImplementedError("normalize_submission")
