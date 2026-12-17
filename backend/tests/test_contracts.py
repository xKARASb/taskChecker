import pytest
from app.grading.contracts import (
    Checkpoint,
    CheckpointType,
    ExpectedValue,
    ExtractedNumber,
    FinalReport,
    LogicPointGrade,
    NormalizedSubmission,
    Rubric,
    StepStatus,
)
from app.grading.hashing import normalized_submission_hash
from app.grading.safety import quote_in_submission, wrap_student_submission
from pydantic import ValidationError


def _numeric(checkpoint_id: str, score: float) -> Checkpoint:
    return Checkpoint(
        id=checkpoint_id,
        title=checkpoint_id,
        type=CheckpointType.NUMERIC,
        max_score=score,
        expected_values=[ExpectedValue(quantity="TC", value=150, unit="руб.")],
    )


def test_alternative_formulas_are_optional_on_a_stored_rubric() -> None:
    checkpoint = Checkpoint.model_validate(
        {
            "id": "tc",
            "title": "Общие издержки",
            "type": "numeric",
            "max_score": 1,
            "expected_values": [{"quantity": "TC", "value": 90, "unit": "руб."}],
        }
    )
    assert checkpoint.alternative_formulas == []
    rubric = Rubric(
        max_score=1,
        checkpoints=[
            checkpoint.model_copy(update={"alternative_formulas": ["TC = FC + VC"]}),
        ],
    )
    restored = Rubric.model_validate(rubric.model_dump(mode="json"))
    assert restored.checkpoints[0].alternative_formulas == ["TC = FC + VC"]


def test_rubric_accepts_a_hybrid_chain() -> None:
    rubric = Rubric(
        max_score=5,
        entities=["TC", "MC"],
        checkpoints=[
            _numeric("tc", 2),
            Checkpoint(
                id="mc",
                title="Предельные издержки",
                type=CheckpointType.HYBRID,
                max_score=3,
                deterministic_max_score=2,
                logic_max_score=1,
                depends_on=["tc"],
                expected_values=[ExpectedValue(quantity="MC", value=10, unit="руб.")],
                expected_formula="MC = dTC/dQ",
                rubric_criteria=["объясняет, что MC — производная TC"],
            ),
        ],
    )
    assert rubric.checkpoints[1].depends_on == ["tc"]


def test_rubric_rejects_forward_dependency() -> None:
    with pytest.raises(ValidationError):
        Rubric(
            max_score=2,
            checkpoints=[
                Checkpoint(
                    id="later",
                    title="later",
                    type=CheckpointType.NUMERIC,
                    max_score=1,
                    depends_on=["earlier"],
                ),
                _numeric("earlier", 1),
            ],
        )


def test_logic_point_requires_a_quote_for_credit() -> None:
    with pytest.raises(ValidationError):
        LogicPointGrade(
            checkpoint_id="why",
            score=1,
            max_score=1,
            quote="  ",
            justification="нет цитаты",
            status=StepStatus.CORRECT,
        )


def test_final_report_rejects_score_above_max() -> None:
    with pytest.raises(ValidationError):
        FinalReport(breakdown=[], final_score=3, max_score=2, feedback=[])


def test_hash_ignores_content_hash_and_key_order() -> None:
    number = ExtractedNumber(
        quantity="TC",
        raw_text="150 руб.",
        value=150,
        unit="руб.",
        normalized_value=150,
        normalized_unit="руб.",
    )
    first = NormalizedSubmission(numbers=[number], content_hash="stale")
    second = NormalizedSubmission(numbers=[number])
    assert normalized_submission_hash(first) == normalized_submission_hash(second)
    assert len(normalized_submission_hash(first)) == 64


def test_student_text_is_wrapped_and_quotes_are_exact() -> None:
    text = "Ответ: прибыль равна 10."
    wrapped = wrap_student_submission(text)
    assert wrapped.startswith("<student_submission>")
    assert "прибыль равна 10" in wrapped
    assert quote_in_submission("прибыль равна 10", text)
    assert not quote_in_submission("прибыль равна 11", text)
    assert not quote_in_submission("   ", text)
