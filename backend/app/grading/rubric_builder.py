"""Stage 1. RubricBuilderAgent.

Runs when a teacher creates or updates a task. Persist the ``Rubric`` on
``rubrics.body`` for that ``task_version``. Do not call this per submission.
Use ``Settings.model_name(ModelRole.STRONG)`` and temperature in 0.0–0.2.
The model sees the task text, the reference solution, ``max_score``, and
optional guidelines. It does not see student work.

The returned ``Rubric`` must validate. Checkpoint ``max_score`` values sum to
``max_score``. ``depends_on`` lists earlier checkpoint ids only. Hybrid
checkpoints set both ``deterministic_max_score`` and ``logic_max_score``.

Call ``app.llm.structured.complete_structured`` with ``ModelRole.STRONG`` and
``response_model=Rubric``. This stage does not pass ``student_text``.
"""

from app.grading.contracts import Rubric
from app.llm.base import LLMProvider


async def build_rubric(
    *,
    provider: LLMProvider,
    task_text: str,
    reference_solution: str,
    max_score: float,
    guidelines: str | None,
    model: str,
) -> Rubric:
    """Build a rubric document. ``model`` is the strong GigaChat model id."""

    raise NotImplementedError("build_rubric")
