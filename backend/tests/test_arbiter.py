import json

import pytest
from app.grading.arbiter import ARBITER_TEMPERATURE, arbitrate
from app.grading.contracts import (
    Checkpoint,
    CheckpointDeterministicResult,
    CheckpointType,
    DeterministicResult,
    ErrorKind,
    ExpectedValue,
    GradingMode,
    LogicGrade,
    LogicPointGrade,
    Rubric,
    StepStatus,
)
from app.llm.base import LLMProvider, LLMRequest, LLMResponse, LLMTimeoutError
from app.llm.mock import MockLLMProvider
from app.llm.structured import INJECTION_SAFETY_PREAMBLE


def _rubric() -> Rubric:
    return Rubric(
        max_score=5,
        entities=["TC", "MC"],
        checkpoints=[
            Checkpoint(
                id="tc",
                title="Общие издержки",
                type=CheckpointType.NUMERIC,
                max_score=2,
                expected_values=[ExpectedValue(quantity="TC", value=150, unit="руб.")],
                common_mistakes=["забыли постоянные издержки"],
            ),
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
                rubric_criteria=["верно объясняет, что MC — производная TC"],
            ),
        ],
    )


def _det(*rows: CheckpointDeterministicResult) -> DeterministicResult:
    return DeterministicResult(checkpoints=list(rows))


def _row(
    checkpoint_id: str,
    *,
    status: StepStatus,
    score: float,
    max_score: float,
    cascade_from: list[str] | None = None,
    method_correct: bool | None = None,
    numeric_correct: bool | None = None,
    formula_correct: bool | None = None,
) -> CheckpointDeterministicResult:
    return CheckpointDeterministicResult(
        checkpoint_id=checkpoint_id,
        status=status,
        score=score,
        max_score=max_score,
        cascade_from=cascade_from or [],
        method_correct=method_correct,
        numeric_correct=numeric_correct,
        formula_correct=formula_correct,
    )


def _logic(quote: str = "MC — это производная", *, needs_manual_review: bool = False) -> LogicGrade:
    return LogicGrade(
        needs_manual_review=needs_manual_review,
        points=[
            LogicPointGrade(
                checkpoint_id="mc",
                score=1,
                max_score=1,
                quote=quote,
                justification="студент верно связал MC и TC",
                status=StepStatus.CORRECT,
            )
        ],
    )


def _cascade_inputs() -> tuple[DeterministicResult, LogicGrade]:
    deterministic = _det(
        _row(
            "tc",
            status=StepStatus.INCORRECT,
            score=0,
            max_score=2,
            method_correct=True,
            numeric_correct=False,
        ),
        _row(
            "mc",
            status=StepStatus.METHODOLOGICALLY_CORRECT,
            score=2,
            max_score=2,
            cascade_from=["tc"],
            method_correct=True,
            numeric_correct=False,
            formula_correct=True,
        ),
    )
    return deterministic, _logic()


def _feedback_body(items: list[dict[str, str]]) -> str:
    return json.dumps({"feedback": items}, ensure_ascii=False)


def _clean_feedback() -> str:
    return _feedback_body(
        [
            {
                "checkpoint_id": "tc",
                "what_is_right": "Постоянные издержки учтены.",
                "error_kind": "arithmetic",
                "where": "Сбой в сложении слагаемых.",
                "review_topic": "общие издержки",
            },
            {
                "checkpoint_id": "mc",
                "what_is_right": "Метод для предельных издержек применён верно.",
                "error_kind": "none",
                "where": "Число тянется из предыдущего шага.",
                "review_topic": "общие издержки",
            },
        ]
    )


def _leaky_feedback() -> str:
    return _feedback_body(
        [
            {
                "checkpoint_id": "tc",
                "what_is_right": "Верный ответ TC = 150 руб.",
                "error_kind": "arithmetic",
                "where": "Нужно было получить 150.",
                "review_topic": "издержки",
            },
            {
                "checkpoint_id": "mc",
                "what_is_right": "Формула MC = dTC/dQ.",
                "error_kind": "none",
                "where": "Сверьтесь с dTC/dQ.",
                "review_topic": "производная",
            },
        ]
    )


def _joined(report_feedback: list) -> str:
    return "\n".join(
        "\n".join((item.what_is_right, item.where, item.review_topic)) for item in report_feedback
    )


class _TimeoutProvider(LLMProvider):
    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        raise LLMTimeoutError("timed out")


@pytest.mark.asyncio
async def test_scores_are_deterministic_and_practice_hides_the_reference() -> None:
    deterministic, logic = _cascade_inputs()
    provider = MockLLMProvider(script=[f"Отзыв:\n```json\n{_clean_feedback()}\n```"])

    report = await arbitrate(
        provider=provider,
        rubric=_rubric(),
        deterministic=deterministic,
        logic=logic,
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
        score_decimals=2,
    )

    rows = [
        (item.checkpoint_id, item.score, item.status, item.cascade) for item in report.breakdown
    ]
    assert rows == [
        ("tc", 0, StepStatus.INCORRECT, False),
        ("mc", 3, StepStatus.METHODOLOGICALLY_CORRECT, True),
    ]
    assert report.final_score == 3
    assert report.max_score == 5
    assert report.needs_manual_review is False
    assert report.spoiler_included is False
    assert report.feedback[0].what_is_right == "Постоянные издержки учтены."
    assert report.feedback[0].error_kind is ErrorKind.ARITHMETIC
    text = _joined(report.feedback)
    assert "150" not in text
    assert "dTC/dQ" not in text

    request = provider.calls[0]
    assert request.model == "strong-model"
    assert request.temperature == ARBITER_TEMPERATURE
    assert request.messages[0].content.startswith(INJECTION_SAFETY_PREAMBLE)
    schema = json.dumps(request.json_schema)
    assert "final_score" not in schema
    assert "what_is_right" in schema
    user = request.messages[1].content
    assert "<student_submission>" not in user
    assert "150" not in user
    assert "dTC/dQ" not in user
    assert "expected_values" not in user
    assert "expected_formula" not in user


@pytest.mark.asyncio
async def test_practice_retries_then_strips_leaked_reference_fragments() -> None:
    deterministic, logic = _cascade_inputs()
    provider = MockLLMProvider(script=[_leaky_feedback(), _leaky_feedback()])

    report = await arbitrate(
        provider=provider,
        rubric=_rubric(),
        deterministic=deterministic,
        logic=logic,
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
    )

    assert len(provider.calls) == 2
    assert _LEAK_NOTE_FRAGMENT in provider.calls[1].messages[1].content
    text = _joined(report.feedback)
    assert "150" not in text
    assert "dTC/dQ" not in text
    assert report.spoiler_included is False
    assert report.final_score == 3
    assert report.needs_manual_review is False


@pytest.mark.asyncio
async def test_practice_keeps_a_clean_rewrite_and_numbers_from_the_student_quote() -> None:
    deterministic, logic = _cascade_inputs()
    logic = _logic(quote="У меня TC равен 150")
    leak = _feedback_body(
        [
            {
                "checkpoint_id": "tc",
                "what_is_right": "Эталон 150 и формула MC = dTC/dQ.",
                "error_kind": "arithmetic",
                "where": "смотри dTC/dQ",
                "review_topic": "издержки",
            }
        ]
    )
    clean = _feedback_body(
        [
            {
                "checkpoint_id": "tc",
                "what_is_right": "Вы сами написали 150, дальше сбой в сложении.",
                "error_kind": "arithmetic",
                "where": "Ошибка в арифметике, не в цитате.",
                "review_topic": "сложение",
            }
        ]
    )
    provider = MockLLMProvider(script=[leak, clean])

    report = await arbitrate(
        provider=provider,
        rubric=_rubric(),
        deterministic=deterministic,
        logic=logic,
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
    )

    text = _joined(report.feedback)
    assert "Вы сами написали 150" in text
    assert "dTC/dQ" not in text
    assert report.feedback[1].what_is_right.startswith("В шаге «Предельные издержки»")
    assert report.spoiler_included is False


@pytest.mark.asyncio
async def test_exam_shows_expected_values_and_marks_the_spoiler() -> None:
    deterministic, logic = _cascade_inputs()
    provider = MockLLMProvider(script=[_clean_feedback()])

    report = await arbitrate(
        provider=provider,
        rubric=_rubric(),
        deterministic=deterministic,
        logic=logic,
        grading_mode=GradingMode.EXAM,
        model="strong-model",
    )

    user = provider.calls[0].messages[1].content
    assert "expected_values" in user
    assert "dTC/dQ" in user
    assert "150" in user
    assert report.spoiler_included is True
    assert report.feedback[-1].checkpoint_id is None
    assert "TC = 150 руб." in report.feedback[-1].where
    assert "MC = dTC/dQ" in report.feedback[-1].where
    assert report.final_score == 3


@pytest.mark.asyncio
async def test_llm_failure_uses_russian_template_and_flags_review() -> None:
    deterministic, logic = _cascade_inputs()
    provider = MockLLMProvider(script=['{"final_score": 0, "feedback": []}', "не json"])

    report = await arbitrate(
        provider=provider,
        rubric=_rubric(),
        deterministic=deterministic,
        logic=logic,
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
    )

    assert len(provider.calls) == 2
    assert report.needs_manual_review is True
    assert report.final_score == 3
    assert report.spoiler_included is False
    text = _joined(report.feedback)
    assert "Арифметическая ошибка." in text
    assert "применён верно к своему промежуточному значению" in text
    assert "Общие издержки" in report.feedback[1].review_topic
    assert "150" not in text
    assert "dTC/dQ" not in text


@pytest.mark.asyncio
async def test_transport_error_falls_back_to_the_template() -> None:
    deterministic, logic = _cascade_inputs()
    provider = _TimeoutProvider()

    report = await arbitrate(
        provider=provider,
        rubric=_rubric(),
        deterministic=deterministic,
        logic=logic,
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
    )

    assert provider.calls == 1
    assert report.needs_manual_review is True
    assert report.breakdown[0].score == 0
    assert report.breakdown[1].score == 3
    assert "Арифметическая ошибка." in report.feedback[0].where


@pytest.mark.asyncio
async def test_template_names_method_formula_and_economic_conclusion() -> None:
    rubric = Rubric(
        max_score=4,
        checkpoints=[
            Checkpoint(
                id="method",
                title="Метод",
                type=CheckpointType.NUMERIC,
                max_score=1,
                expected_values=[ExpectedValue(quantity="P", value=80)],
            ),
            Checkpoint(
                id="formula",
                title="Формула прибыли",
                type=CheckpointType.FORMULA,
                max_score=1,
                expected_formula="Profit = TR - TC",
            ),
            Checkpoint(
                id="econ",
                title="Сдвиг кривой",
                type=CheckpointType.ECONOMIC_LOGIC,
                max_score=1,
                rubric_criteria=["направление сдвига"],
            ),
            Checkpoint(
                id="partial",
                title="Гибрид",
                type=CheckpointType.HYBRID,
                max_score=1,
                deterministic_max_score=0.5,
                logic_max_score=0.5,
            ),
        ],
    )
    deterministic = _det(
        _row(
            "method",
            status=StepStatus.INCORRECT,
            score=0,
            max_score=1,
            method_correct=False,
            numeric_correct=False,
        ),
        _row(
            "formula",
            status=StepStatus.INCORRECT,
            score=0,
            max_score=1,
            formula_correct=False,
        ),
        _row("econ", status=StepStatus.SKIPPED, score=0, max_score=0),
        _row(
            "partial",
            status=StepStatus.INCORRECT,
            score=0,
            max_score=0.5,
            numeric_correct=False,
            method_correct=True,
        ),
    )
    logic = LogicGrade(
        points=[
            LogicPointGrade(
                checkpoint_id="econ",
                score=0,
                max_score=1,
                quote="",
                justification="",
                status=StepStatus.INCORRECT,
            ),
            LogicPointGrade(
                checkpoint_id="partial",
                score=0.5,
                max_score=0.5,
                quote="кривая сдвигается",
                justification="направление названо",
                status=StepStatus.CORRECT,
            ),
        ]
    )
    provider = MockLLMProvider(script=['{"feedback": []}'])

    report = await arbitrate(
        provider=provider,
        rubric=rubric,
        deterministic=deterministic,
        logic=logic,
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
    )

    by_id = {item.checkpoint_id: item for item in report.feedback}
    assert by_id["method"].error_kind is ErrorKind.METHOD
    assert "Ошибка в методе решения." in by_id["method"].where
    assert by_id["formula"].error_kind is ErrorKind.FORMULA
    assert "Ошибка в формуле." in by_id["formula"].where
    assert by_id["econ"].error_kind is ErrorKind.ECONOMIC_CONCLUSION
    assert "Ошибка в экономическом выводе." in by_id["econ"].where
    assert by_id["partial"].error_kind is ErrorKind.ARITHMETIC
    assert report.breakdown[3].status is StepStatus.PARTIAL
    assert report.breakdown[3].score == 0.5
    assert report.final_score == 0.5
    assert "Profit = TR - TC" not in _joined(report.feedback)
    assert "80" not in _joined(report.feedback)
    assert report.needs_manual_review is False


@pytest.mark.asyncio
async def test_half_up_rounding_and_cap_follow_the_course_rule() -> None:
    wide = Rubric(
        max_score=5,
        checkpoints=[
            Checkpoint(
                id="only",
                title="Округление",
                type=CheckpointType.NUMERIC,
                max_score=5,
                expected_values=[ExpectedValue(quantity="X", value=999)],
            )
        ],
    )
    half = _det(_row("only", status=StepStatus.PARTIAL, score=2.5, max_score=5))
    provider = MockLLMProvider(script=['{"feedback": []}'])

    rounded = await arbitrate(
        provider=provider,
        rubric=wide,
        deterministic=half,
        logic=LogicGrade(points=[]),
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
        score_decimals=0,
    )
    assert rounded.final_score == 3
    assert rounded.breakdown[0].score == 2.5

    tight = Rubric(
        max_score=1.5,
        checkpoints=[
            Checkpoint(
                id="only",
                title="Потолок",
                type=CheckpointType.NUMERIC,
                max_score=1.5,
                expected_values=[ExpectedValue(quantity="X", value=999)],
            )
        ],
    )
    capped = await arbitrate(
        provider=MockLLMProvider(script=['{"feedback": []}']),
        rubric=tight,
        deterministic=_det(_row("only", status=StepStatus.CORRECT, score=1.5, max_score=1.5)),
        logic=LogicGrade(points=[]),
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
        score_decimals=0,
    )
    assert capped.final_score == 1.5

    thousandths = await arbitrate(
        provider=MockLLMProvider(script=['{"feedback": []}']),
        rubric=wide,
        deterministic=_det(_row("only", status=StepStatus.PARTIAL, score=1.005, max_score=5)),
        logic=LogicGrade(points=[]),
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
        score_decimals=2,
    )
    assert thousandths.final_score == 1.01


@pytest.mark.asyncio
async def test_needs_manual_review_is_propagated_from_both_stages() -> None:
    deterministic, logic = _cascade_inputs()
    logic.needs_manual_review = True
    provider = MockLLMProvider(script=[_clean_feedback()])

    from_logic = await arbitrate(
        provider=provider,
        rubric=_rubric(),
        deterministic=deterministic,
        logic=logic,
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
    )
    assert from_logic.needs_manual_review is True
    assert from_logic.final_score == 3
    assert from_logic.feedback[0].what_is_right == "Постоянные издержки учтены."

    flagged = _det(
        _row("tc", status=StepStatus.NEEDS_MANUAL_REVIEW, score=0, max_score=2),
        _row(
            "mc",
            status=StepStatus.CORRECT,
            score=2,
            max_score=2,
            method_correct=True,
            numeric_correct=True,
            formula_correct=True,
        ),
    )
    from_det = await arbitrate(
        provider=MockLLMProvider(script=['{"feedback": []}']),
        rubric=_rubric(),
        deterministic=flagged,
        logic=_logic(),
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
    )
    assert from_det.needs_manual_review is True
    assert from_det.breakdown[0].status is StepStatus.NEEDS_MANUAL_REVIEW
    assert "проверить вручную" in from_det.feedback[0].where


@pytest.mark.asyncio
async def test_ecf_zero_keeps_the_method_status_with_no_points() -> None:
    rubric = Rubric(
        max_score=2,
        checkpoints=[
            Checkpoint(
                id="next",
                title="Следующий шаг",
                type=CheckpointType.NUMERIC,
                max_score=2,
                expected_values=[ExpectedValue(quantity="Q", value=40)],
            )
        ],
    )
    provider = MockLLMProvider(script=['{"feedback": []}'])

    report = await arbitrate(
        provider=provider,
        rubric=rubric,
        deterministic=_det(
            _row(
                "next",
                status=StepStatus.METHODOLOGICALLY_CORRECT,
                score=0,
                max_score=2,
                cascade_from=["prev"],
                method_correct=True,
                numeric_correct=False,
            )
        ),
        logic=LogicGrade(points=[]),
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
    )

    assert report.breakdown[0].score == 0
    assert report.breakdown[0].status is StepStatus.METHODOLOGICALLY_CORRECT
    assert report.breakdown[0].cascade is True
    assert report.final_score == 0
    assert report.feedback[0].error_kind is ErrorKind.NONE
    assert "40" not in _joined(report.feedback)


@pytest.mark.asyncio
async def test_percent_alias_of_an_expected_fraction_is_stripped() -> None:
    rubric = Rubric(
        max_score=1,
        checkpoints=[
            Checkpoint(
                id="share",
                title="Доля",
                type=CheckpointType.NUMERIC,
                max_score=1,
                expected_values=[ExpectedValue(quantity="share", value=0.25, unit="%")],
            )
        ],
    )
    leaked = _feedback_body(
        [
            {
                "checkpoint_id": "share",
                "what_is_right": "Ожидалось 0,25, то есть 25%.",
                "error_kind": "arithmetic",
                "where": "не 25 процентов",
                "review_topic": "доли",
            }
        ]
    )
    provider = MockLLMProvider(script=[leaked, leaked])

    report = await arbitrate(
        provider=provider,
        rubric=rubric,
        deterministic=_det(
            _row(
                "share",
                status=StepStatus.INCORRECT,
                score=0,
                max_score=1,
                method_correct=True,
                numeric_correct=False,
            )
        ),
        logic=LogicGrade(points=[]),
        grading_mode=GradingMode.PRACTICE,
        model="strong-model",
    )

    text = _joined(report.feedback)
    assert "0,25" not in text
    assert "25" not in text
    assert report.spoiler_included is False


_LEAK_NOTE_FRAGMENT = "не указывай ожидаемые значения"
