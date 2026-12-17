from uuid import uuid4

import pytest
from app.grading.arbiter import arbitrate
from app.grading.contracts import (
    Checkpoint,
    CheckpointType,
    DeterministicResult,
    ECFPolicy,
    ExpectedValue,
    GradingMode,
    LogicGrade,
    NormalizedSubmission,
    Rubric,
    TaskGradingInput,
)
from app.grading.deterministic import grade_deterministic
from app.grading.logic_grader import grade_logic
from app.grading.normalizer import normalize_submission
from app.grading.pipeline import run_pipeline
from app.grading.rubric_builder import build_rubric
from app.llm.mock import MockLLMProvider


def _rubric() -> Rubric:
    return Rubric(
        max_score=1,
        checkpoints=[
            Checkpoint(
                id="tc",
                title="TC",
                type=CheckpointType.NUMERIC,
                max_score=1,
                expected_values=[ExpectedValue(quantity="TC", value=1)],
            )
        ],
    )


@pytest.mark.asyncio
async def test_stage_stubs_are_not_implemented() -> None:
    provider = MockLLMProvider()
    rubric = _rubric()
    normalized = NormalizedSubmission()
    task = TaskGradingInput(
        task_id=uuid4(),
        version=1,
        text="условие",
        reference_solution="эталон",
        max_score=1,
        rubric=rubric,
    )
    with pytest.raises(NotImplementedError):
        await build_rubric(
            provider=provider,
            task_text="условие",
            reference_solution="эталон",
            max_score=1,
            guidelines=None,
            model="strong",
        )
    with pytest.raises(NotImplementedError):
        await normalize_submission(
            provider=provider, student_text="ответ", rubric=rubric, model="fast"
        )
    with pytest.raises(NotImplementedError):
        grade_deterministic(
            rubric=rubric,
            normalized=normalized,
            tolerance_abs=0.01,
            tolerance_rel=0.01,
            ecf_policy=ECFPolicy.FULL_SCORE,
        )
    with pytest.raises(NotImplementedError):
        await grade_logic(
            provider=provider,
            student_text="ответ",
            rubric=rubric,
            normalized=normalized,
            model="strong",
        )
    with pytest.raises(NotImplementedError):
        await arbitrate(
            provider=provider,
            rubric=rubric,
            deterministic=DeterministicResult(checkpoints=[]),
            logic=LogicGrade(points=[]),
            grading_mode=GradingMode.PRACTICE,
            model="strong",
        )
    with pytest.raises(NotImplementedError):
        await run_pipeline(provider=provider, task=task, submission_text="ответ")
