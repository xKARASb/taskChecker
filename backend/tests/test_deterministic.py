"""Economics examples for stage 3A: elasticity, MR = MC, and market equilibrium."""

import json
from pathlib import Path

from app.grading.contracts import (
    Checkpoint,
    CheckpointType,
    ECFPolicy,
    ExpectedValue,
    ExtractedFormula,
    ExtractedNumber,
    NormalizedSubmission,
    NumericFormulaPolicy,
    Rubric,
    StepStatus,
    TextualClaim,
)
from app.grading.deterministic import grade_deterministic

FULL = ECFPolicy.FULL_SCORE
ZERO = ECFPolicy.ZERO


class _Unset:
    pass


_UNSET = _Unset()


def _number(
    quantity: str,
    value: float,
    *,
    unit: str | None = None,
    normalized_value: float | None = None,
    normalized_unit: str | None | _Unset = _UNSET,
    checkpoint_id: str | None = None,
    raw_text: str | None = None,
) -> ExtractedNumber:
    if isinstance(normalized_unit, _Unset):
        unit_out = unit
    else:
        unit_out = normalized_unit
    return ExtractedNumber(
        checkpoint_id=checkpoint_id,
        quantity=quantity,
        raw_text=raw_text if raw_text is not None else str(value),
        value=value,
        unit=unit,
        normalized_value=value if normalized_value is None else normalized_value,
        normalized_unit=unit_out,
    )


def _numeric(
    checkpoint_id: str,
    quantity: str,
    value: float,
    score: float = 1,
    *,
    unit: str | None = None,
    depends_on: list[str] | None = None,
    formula: str | None = None,
    tolerance_abs: float | None = None,
    tolerance_rel: float | None = None,
) -> Checkpoint:
    return Checkpoint(
        id=checkpoint_id,
        title=checkpoint_id,
        type=CheckpointType.NUMERIC,
        max_score=score,
        depends_on=depends_on or [],
        expected_values=[ExpectedValue(quantity=quantity, value=value, unit=unit)],
        expected_formula=formula,
        tolerance_abs=tolerance_abs,
        tolerance_rel=tolerance_rel,
    )


def _formula(
    checkpoint_id: str,
    expression: str,
    score: float = 1,
    *,
    depends_on: list[str] | None = None,
) -> Checkpoint:
    return Checkpoint(
        id=checkpoint_id,
        title=checkpoint_id,
        type=CheckpointType.FORMULA,
        max_score=score,
        depends_on=depends_on or [],
        expected_formula=expression,
    )


def _rubric(*checkpoints: Checkpoint) -> Rubric:
    return Rubric(
        max_score=sum(checkpoint.max_score for checkpoint in checkpoints),
        checkpoints=list(checkpoints),
    )


def _grade(
    rubric: Rubric,
    numbers: list[ExtractedNumber] | None = None,
    formulas: list[ExtractedFormula] | None = None,
    *,
    tolerance_abs: float | None = None,
    tolerance_rel: float | None = None,
    ecf_policy: ECFPolicy = FULL,
    numeric_formula_policy: NumericFormulaPolicy = NumericFormulaPolicy.AWARD_VALUE,
):
    return grade_deterministic(
        rubric=rubric,
        normalized=NormalizedSubmission(numbers=numbers or [], formulas=formulas or []),
        tolerance_abs=tolerance_abs,
        tolerance_rel=tolerance_rel,
        ecf_policy=ecf_policy,
        numeric_formula_policy=numeric_formula_policy,
    )


def test_tolerance_accepts_the_wider_of_absolute_and_relative() -> None:
    rubric = _rubric(
        _numeric("revenue", "TR", 1000, unit="руб."),
        _numeric("price", "P", 50, unit="руб."),
    )
    result = _grade(
        rubric,
        [
            _number("TR", 1008, unit="руб."),  # abs 1 fails, 0.8% relative passes
            _number("P", 50.8, unit="руб."),  # relative 1% is 0.5, absolute 1 passes
        ],
        tolerance_abs=1,
        tolerance_rel=0.01,
    )
    assert [row.status for row in result.checkpoints] == [StepStatus.CORRECT, StepStatus.CORRECT]

    outside = _grade(
        rubric,
        [_number("TR", 1030, unit="руб."), _number("P", 53, unit="руб.")],
        tolerance_abs=1,
        tolerance_rel=0.01,
    )
    assert [row.status for row in outside.checkpoints] == [
        StepStatus.INCORRECT,
        StepStatus.INCORRECT,
    ]


def test_exact_match_when_both_tolerances_are_off() -> None:
    rubric = _rubric(_numeric("eq", "P", 16))
    exact = _grade(rubric, [_number("P", 16)], tolerance_abs=None, tolerance_rel=None)
    off = _grade(rubric, [_number("P", 16.001)], tolerance_abs=None, tolerance_rel=None)
    assert exact.checkpoints[0].status is StepStatus.CORRECT
    assert off.checkpoints[0].status is StepStatus.INCORRECT
    assert off.checkpoints[0].score == 0


def test_checkpoint_override_replaces_only_the_bound_it_sets() -> None:
    loose = _numeric("loose", "Q", 10)
    tight = _numeric("tight", "P", 16, tolerance_abs=0.001)
    rubric = _rubric(loose, tight)
    result = _grade(
        rubric,
        [_number("Q", 10.4), _number("P", 16.4)],
        tolerance_abs=0.5,
        tolerance_rel=None,
    )
    assert result.checkpoints[0].status is StepStatus.CORRECT
    assert result.checkpoints[1].status is StepStatus.INCORRECT

    inherited = _grade(
        _rubric(_numeric("q", "Q", 100)),
        [_number("Q", 100.005)],
        tolerance_abs=0.01,
        tolerance_rel=None,
    )
    assert inherited.checkpoints[0].status is StepStatus.CORRECT


def test_units_percent_fraction_and_ruble_scales() -> None:
    rubric = _rubric(
        _numeric("share", "s", 0.25, unit="доля"),
        _numeric("rate", "t", 25, unit="%"),
        _numeric("tc", "TC", 1500, unit="руб."),
        _numeric("big", "TR", 2_500_000, unit="руб."),
        _numeric("thousands", "FC", 150_000, unit="руб."),
    )
    result = _grade(
        rubric,
        [
            _number("s", 25, unit="%", normalized_value=25, normalized_unit="%"),
            _number("t", 0.25, unit="доля", normalized_value=0.25, normalized_unit="доля"),
            _number(
                "TC",
                1.5,
                unit="тыс. руб.",
                normalized_value=1.5,
                normalized_unit="тыс. руб.",
                raw_text="1,5 тыс. руб.",
            ),
            _number(
                "TR",
                2.5,
                unit="млн руб.",
                normalized_value=2.5,
                normalized_unit="млн. руб.",
            ),
            _number("FC", 150, unit="тыс.", normalized_value=150, normalized_unit="тыс."),
        ],
        tolerance_abs=None,
        tolerance_rel=None,
    )
    assert [row.status for row in result.checkpoints] == [StepStatus.CORRECT] * 5


def test_already_normalized_rubles_are_not_scaled_again() -> None:
    rubric = _rubric(_numeric("tc", "TC", 1500, unit="руб."))
    # Normalizer rewrote 1.5 тыс. into 1500 and left the original unit only on `unit`.
    result = _grade(
        rubric,
        [
            _number(
                "TC",
                1.5,
                unit="тыс. руб.",
                normalized_value=1500,
                normalized_unit=None,
            )
        ],
    )
    assert result.checkpoints[0].status is StepStatus.CORRECT

    incompatible = _grade(
        rubric,
        [_number("TC", 1500, unit="кг", normalized_value=1500, normalized_unit="кг")],
    )
    assert incompatible.checkpoints[0].status is StepStatus.INCORRECT


def test_elasticity_definition_and_error_carried_forward() -> None:
    rubric = _rubric(
        _numeric("dq", "dQ", -20, unit="%"),
        _numeric("dp", "dP", 10, unit="%"),
        _numeric(
            "ed",
            "E_d",
            -2,
            score=2,
            depends_on=["dq", "dp"],
            formula="E_d = dQ/dP",
        ),
        _formula("definition", "E_d = (dQ/Q)/(dP/P)"),
    )
    correct = _grade(
        rubric,
        [
            _number("dQ", -20, unit="%"),
            _number("dP", 10, unit="%"),
            _number("E_d", -2),
        ],
        [ExtractedFormula(checkpoint_id="definition", expression="Ed = (ΔQ/Q)/(ΔP/P)")],
    )
    assert [row.status for row in correct.checkpoints] == [StepStatus.CORRECT] * 4
    assert correct.checkpoints[2].score == 2
    assert correct.checkpoints[2].cascade_from == []

    # Own percent changes: dQ = -10, dP = 10 → E_d = -1, not the reference -2.
    carried = _grade(
        rubric,
        [
            _number("dQ", -10, unit="%"),
            _number("dP", 10, unit="%"),
            _number("E_d", -1),
        ],
        [
            ExtractedFormula(
                checkpoint_id="definition",
                expression="E_d = (dQ/dP)*(P/Q)",
            )
        ],
    )
    change_q, change_p, elasticity, definition = carried.checkpoints
    assert change_q.status is StepStatus.INCORRECT
    assert change_p.status is StepStatus.CORRECT
    assert elasticity.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert elasticity.method_correct is True
    assert elasticity.numeric_correct is False
    assert elasticity.formula_correct is None
    assert elasticity.cascade_from == ["dq"]
    assert elasticity.score == 2
    assert definition.status is StepStatus.CORRECT
    assert definition.formula_correct is True
    assert definition.numeric_correct is None


def test_profit_maximum_when_mr_equals_mc() -> None:
    rubric = _rubric(
        _numeric("mc", "MC", 20, unit="руб."),
        _numeric(
            "q",
            "Q",
            20,
            score=2,
            depends_on=["mc"],
            formula="MC = 100 - 4*Q",
        ),
        _formula("rule", "MR = MC"),
    )
    carried = _grade(
        rubric,
        [_number("MC", 30, unit="руб."), _number("Q", 17.5)],
        [
            ExtractedFormula(
                checkpoint_id="rule",
                expression="предельный доход = предельные издержки",
            )
        ],
    )
    marginal, quantity, rule = carried.checkpoints
    assert marginal.status is StepStatus.INCORRECT
    assert quantity.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert quantity.score == 2
    assert quantity.cascade_from == ["mc"]
    assert quantity.numeric_correct is False
    assert quantity.method_correct is True
    # (100 - 30) / 4 = 17.5, the student's own optimum, not Q = 20.
    assert rule.status is StepStatus.CORRECT
    assert rule.formula_correct is True

    recovered = _grade(
        rubric,
        [_number("MC", 30, unit="руб."), _number("Q", 20)],
        [ExtractedFormula(expression="MC = MR")],
    )
    assert recovered.checkpoints[1].status is StepStatus.CORRECT
    assert recovered.checkpoints[1].cascade_from == []
    assert recovered.checkpoints[2].status is StepStatus.CORRECT


def test_equilibrium_chain_uses_the_student_curve() -> None:
    rubric = _rubric(
        _numeric("a", "a", 100),
        _numeric("b", "b", 2),
        _numeric("c", "c", 20),
        _numeric("d", "d", 3),
        _numeric(
            "p",
            "P",
            16,
            score=2,
            depends_on=["a", "b", "c", "d"],
            formula="P = (a - c)/(b + d)",
        ),
        _numeric(
            "q",
            "Q",
            68,
            score=2,
            depends_on=["a", "b", "p"],
            formula="Q = a - b*P",
        ),
        _formula("market", "Q_d = Q_s"),
        Checkpoint(
            id="shift",
            title="сдвиг",
            type=CheckpointType.ECONOMIC_LOGIC,
            max_score=1,
            rubric_criteria=["объясняет сдвиг спроса"],
        ),
    )
    # Student demand intercept is 90. P = (90-20)/(2+3) = 14, Q = 90 - 2*14 = 62.
    result = _grade(
        rubric,
        [
            _number("a", 90),
            _number("b", 2),
            _number("c", 20),
            _number("d", 3),
            _number("P", 14),
            _number("Q", 62),
        ],
        [ExtractedFormula(expression="Qs = Qd")],
    )
    by_id = {row.checkpoint_id: row for row in result.checkpoints}
    assert [row.checkpoint_id for row in result.checkpoints] == [
        "a",
        "b",
        "c",
        "d",
        "p",
        "q",
        "market",
        "shift",
    ]
    assert by_id["a"].status is StepStatus.INCORRECT
    assert by_id["b"].status is StepStatus.CORRECT
    assert by_id["p"].status is StepStatus.METHODOLOGICALLY_CORRECT
    assert by_id["p"].cascade_from == ["a"]
    assert by_id["p"].score == 2
    assert by_id["q"].status is StepStatus.METHODOLOGICALLY_CORRECT
    assert by_id["q"].cascade_from == ["a", "p"]
    assert by_id["q"].method_correct is True
    assert by_id["q"].numeric_correct is False
    assert by_id["market"].status is StepStatus.CORRECT
    assert by_id["shift"].status is StepStatus.SKIPPED
    assert by_id["shift"].score == 0
    assert by_id["shift"].max_score == 0


def test_ecf_zero_policy_keeps_the_flag_and_awards_nothing() -> None:
    rubric = _rubric(
        _numeric("tc", "TC", 150, unit="руб."),
        _numeric(
            "profit",
            "Profit",
            50,
            score=2,
            unit="руб.",
            depends_on=["tc"],
            formula="Profit = TR - TC",
        ),
    )
    result = _grade(
        rubric,
        [
            _number("TR", 200, unit="руб."),
            _number("TC", 180, unit="руб."),
            _number("Profit", 20, unit="руб."),
        ],
        ecf_policy=ZERO,
    )
    assert result.checkpoints[1].status is StepStatus.METHODOLOGICALLY_CORRECT
    assert result.checkpoints[1].score == 0
    assert result.checkpoints[1].max_score == 2
    assert result.checkpoints[1].cascade_from == ["tc"]


def test_local_arithmetic_error_is_not_carried_forward() -> None:
    rubric = _rubric(
        _numeric("tr", "TR", 200, unit="руб."),
        _numeric("tc", "TC", 150, unit="руб."),
        _numeric(
            "profit",
            "Profit",
            50,
            score=2,
            unit="руб.",
            depends_on=["tr", "tc"],
            formula="π = TR - TC",
        ),
    )
    result = _grade(
        rubric,
        [
            _number("TR", 200, unit="руб."),
            _number("TC", 150, unit="руб."),
            _number("прибыль", 40, unit="руб."),
        ],
        [ExtractedFormula(checkpoint_id="profit", expression="П = TR − TC")],
    )
    profit = result.checkpoints[2]
    assert profit.status is StepStatus.PARTIAL
    assert profit.cascade_from == []
    assert profit.numeric_correct is False
    assert profit.formula_correct is True
    assert profit.method_correct is True
    assert profit.score == 1


def test_right_final_answer_is_correct_even_if_an_input_was_wrong() -> None:
    rubric = _rubric(
        _numeric("tc", "TC", 150, unit="руб."),
        _numeric(
            "profit",
            "Profit",
            50,
            depends_on=["tc"],
            formula="Profit = TR - TC",
        ),
    )
    result = _grade(
        rubric,
        [
            _number("TR", 200, unit="руб."),
            _number("TC", 180, unit="руб."),
            _number("Profit", 50, unit="руб."),
        ],
    )
    assert result.checkpoints[1].status is StepStatus.CORRECT
    assert result.checkpoints[1].numeric_correct is True
    assert result.checkpoints[1].cascade_from == []


def test_partial_credit_is_proportional_to_the_matched_numbers() -> None:
    rubric = _rubric(
        Checkpoint(
            id="both",
            title="равновесие",
            type=CheckpointType.NUMERIC,
            max_score=2,
            expected_values=[
                ExpectedValue(quantity="P", value=16),
                ExpectedValue(quantity="Q", value=68),
            ],
        )
    )
    result = _grade(rubric, [_number("P", 16), _number("Q", 60)])
    row = result.checkpoints[0]
    assert row.status is StepStatus.PARTIAL
    assert row.score == 1
    assert row.numeric_correct is False
    assert row.max_score == 2


def test_hybrid_scores_only_the_deterministic_part() -> None:
    rubric = _rubric(
        Checkpoint(
            id="mc",
            title="предельные издержки",
            type=CheckpointType.HYBRID,
            max_score=3,
            deterministic_max_score=2,
            logic_max_score=1,
            expected_values=[ExpectedValue(quantity="MC", value=10, unit="руб.")],
            expected_formula="MC = dTC/dQ",
            rubric_criteria=["MC — производная TC"],
        )
    )
    formula_only = _grade(
        rubric,
        [_number("MC", 12, unit="руб.")],
        [ExtractedFormula(expression="MC = d(TC)/d(Q)")],
    )
    row = formula_only.checkpoints[0]
    assert row.status is StepStatus.PARTIAL
    assert row.score == 1
    assert row.max_score == 2
    assert row.formula_correct is True
    assert row.numeric_correct is False

    both = _grade(
        rubric,
        [_number("MC", 10, unit="руб.")],
        [ExtractedFormula(expression="MC = dTC/dQ")],
    )
    assert both.checkpoints[0].status is StepStatus.CORRECT
    assert both.checkpoints[0].score == 2


def test_formula_equivalence_for_economics_notation() -> None:
    cases = [
        ("MR = MC", "MC = MR"),
        ("MR = MC", "MR - MC = 0"),
        ("MR = MC", "2*(MR - MC) = 0"),
        ("Profit = TR - TC", "π = TR − TC"),
        ("Profit = TR - TC", "прибыль = TR - TC"),
        ("TC = FC + VC", "VC = TC - FC"),
        ("Q_d = 100 - 2*P", "Qd = 100 - 2P"),
        ("Q_d = 100 - 2*P", "100 - 2*P = Q_d"),
        ("TR = P*Q", "TR = P·Q"),
        ("TR = 2*Q**2", "TR = 2Q²"),
        ("MC = dTC/dQ", "MC = d(TC)/d(Q)"),
        ("E_d = (dQ/Q)/(dP/P)", "E_d = (dQ/dP)*(P/Q)"),
    ]
    for expected, student in cases:
        result = _grade(
            _rubric(_formula("f", expected)),
            formulas=[ExtractedFormula(expression=student)],
        )
        row = result.checkpoints[0]
        assert row.status is StepStatus.CORRECT, student
        assert row.formula_correct is True


def test_formula_difference_is_incorrect() -> None:
    result = _grade(
        _rubric(_formula("f", "Q_d = 100 - 2*P")),
        formulas=[ExtractedFormula(expression="Q_d = 100 - 3*P")],
    )
    row = result.checkpoints[0]
    assert row.status is StepStatus.INCORRECT
    assert row.formula_correct is False
    assert row.score == 0


def test_unsafe_formula_is_not_executed(tmp_path) -> None:
    sentinel = tmp_path / "pwned"
    payload = f"__import__('os').system('touch {sentinel}')"
    result = _grade(
        _rubric(_formula("f", "MR = MC")),
        formulas=[ExtractedFormula(expression=payload)],
    )
    assert not sentinel.exists()
    assert result.checkpoints[0].status is StepStatus.INCORRECT
    assert result.checkpoints[0].formula_correct is False

    quoted = _grade(
        _rubric(_formula("f", "P = 1")),
        formulas=[ExtractedFormula(expression="eval('1+1')")],
    )
    assert quoted.checkpoints[0].formula_correct is False


def test_follow_on_value_that_does_not_fit_the_formula_is_incorrect() -> None:
    rubric = _rubric(
        _numeric("tc", "TC", 150, unit="руб."),
        _numeric(
            "profit",
            "Profit",
            50,
            score=2,
            unit="руб.",
            depends_on=["tc"],
            formula="Profit = TR - TC",
        ),
    )
    # 200 - 180 = 20, and the reference profit is 50. 40 matches neither.
    result = _grade(
        rubric,
        [
            _number("TR", 200, unit="руб."),
            _number("TC", 180, unit="руб."),
            _number("Profit", 40, unit="руб."),
        ],
    )
    profit = result.checkpoints[1]
    assert profit.status is StepStatus.INCORRECT
    assert profit.score == 0
    assert profit.cascade_from == []
    assert profit.method_correct is False


def test_listed_alternative_scores_when_the_symbols_differ() -> None:
    rubric = _rubric(
        Checkpoint(
            id="ac_formula",
            title="средние издержки",
            type=CheckpointType.FORMULA,
            max_score=1,
            expected_formula="AC = TC/Q",
            alternative_formulas=["AC = AFC + AVC"],
        )
    )
    accepted = _grade(
        rubric,
        formulas=[ExtractedFormula(expression="AVC + AFC = AC")],
    )
    assert accepted.checkpoints[0].status is StepStatus.CORRECT
    assert accepted.checkpoints[0].formula_correct is True

    rejected = _grade(
        rubric,
        formulas=[ExtractedFormula(expression="AC = TC - Q")],
    )
    assert rejected.checkpoints[0].status is StepStatus.INCORRECT
    assert rejected.checkpoints[0].formula_correct is False
    assert rejected.checkpoints[0].score == 0


def test_right_value_keeps_its_points_when_the_formula_form_differs() -> None:
    rubric = _rubric(
        _numeric("ac", "AC", 22.5, score=2, unit="руб.", formula="AC = TC/4"),
    )
    awarded = _grade(
        rubric,
        [_number("AC", 22.5, unit="руб.", checkpoint_id="ac")],
        [ExtractedFormula(checkpoint_id="ac", expression="AC = AFC + AVC")],
    )
    row = awarded.checkpoints[0]
    assert row.status is StepStatus.CORRECT
    assert row.score == 2
    assert row.numeric_correct is True
    assert row.formula_correct is False

    listed = rubric.checkpoints[0].model_copy(
        update={"alternative_formulas": ["AC = AFC + AVC"]}
    )
    recognized = _grade(
        _rubric(listed),
        [_number("AC", 22.5, unit="руб.", checkpoint_id="ac")],
        [ExtractedFormula(checkpoint_id="ac", expression="AC = AFC + AVC")],
    )
    assert recognized.checkpoints[0].formula_correct is True
    assert recognized.checkpoints[0].score == 2

    coupled = _grade(
        rubric,
        [_number("AC", 22.5, unit="руб.", checkpoint_id="ac")],
        [ExtractedFormula(checkpoint_id="ac", expression="AC = AFC + AVC")],
        numeric_formula_policy=NumericFormulaPolicy.REQUIRE_FORMULA,
    )
    assert coupled.checkpoints[0].status is StepStatus.PARTIAL
    assert coupled.checkpoints[0].score == 1
    assert coupled.checkpoints[0].numeric_correct is True


def test_missing_number_is_read_from_the_student_equation() -> None:
    rubric = _rubric(
        _numeric("ed", "E_d", -0.5, score=2, unit="доля", formula="E_d = dQdP * 20 / Q"),
    )
    result = _grade(
        rubric,
        formulas=[ExtractedFormula(checkpoint_id="ed", expression="E_d = -0.5")],
    )
    row = result.checkpoints[0]
    assert row.status is StepStatus.CORRECT
    assert row.score == 2
    assert row.numeric_correct is True

    costs = _rubric(_numeric("ac", "AC", 22.5, score=2, unit="руб.", formula="AC = TC/4"))
    from_parts = _grade(
        costs,
        [
            _number("AFC", 12.5, unit="руб."),
            _number("AVC", 10, unit="руб."),
        ],
        [ExtractedFormula(checkpoint_id="ac", expression="AC = AFC + AVC")],
    )
    assert from_parts.checkpoints[0].status is StepStatus.CORRECT
    assert from_parts.checkpoints[0].score == 2

    withheld = _grade(
        costs,
        [
            _number("AFC", 12.5, unit="руб."),
            _number("AVC", 10, unit="руб."),
        ],
        [ExtractedFormula(checkpoint_id="ac", expression="AC = AFC + AVC")],
        numeric_formula_policy=NumericFormulaPolicy.REQUIRE_FORMULA,
    )
    assert withheld.checkpoints[0].status is StepStatus.INCORRECT
    assert withheld.checkpoints[0].score == 0


def test_explicit_wrong_number_is_not_replaced_by_a_formula() -> None:
    rubric = _rubric(_numeric("ac", "AC", 22.5, score=2, unit="руб.", formula="AC = TC/Q"))
    result = _grade(
        rubric,
        [
            _number("AFC", 12.5, unit="руб."),
            _number("AVC", 10, unit="руб."),
            _number("AC", 30, unit="руб.", checkpoint_id="ac"),
        ],
        [ExtractedFormula(checkpoint_id="ac", expression="AC = AFC + AVC")],
    )
    row = result.checkpoints[0]
    assert row.numeric_correct is False
    assert row.score == 0
    assert row.status is StepStatus.INCORRECT


def test_ecf_follows_a_listed_alternative_method() -> None:
    rubric = _rubric(
        _numeric("tc", "TC", 90, score=2, unit="руб."),
        Checkpoint(
            id="ac",
            title="средние издержки",
            type=CheckpointType.NUMERIC,
            max_score=2,
            depends_on=["tc"],
            expected_values=[ExpectedValue(quantity="AC", value=22.5, unit="руб.")],
            expected_formula="AC = TC/4",
            alternative_formulas=["AC = AFC + AVC"],
        ),
    )
    # TC/4 would be 25. The student used AFC + AVC = 20 instead.
    result = _grade(
        rubric,
        [
            _number("TC", 100, unit="руб."),
            _number("AFC", 12, unit="руб."),
            _number("AVC", 8, unit="руб."),
            _number("AC", 20, unit="руб."),
        ],
    )
    ac = result.checkpoints[1]
    assert result.checkpoints[0].status is StepStatus.INCORRECT
    assert ac.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert ac.method_correct is True
    assert ac.numeric_correct is False
    assert ac.cascade_from == ["tc"]
    assert ac.score == 2

    zeroed = _grade(
        rubric,
        [
            _number("TC", 100, unit="руб."),
            _number("AFC", 12, unit="руб."),
            _number("AVC", 8, unit="руб."),
            _number("AC", 20, unit="руб."),
        ],
        ecf_policy=ZERO,
    )
    assert zeroed.checkpoints[1].status is StepStatus.METHODOLOGICALLY_CORRECT
    assert zeroed.checkpoints[1].score == 0


def test_ecf_evaluates_the_formula_symbol_against_the_quantity_name() -> None:
    rubric = _rubric(
        _numeric("base", "B", 50),
        _numeric(
            "mass",
            "масса",
            500,
            score=2,
            depends_on=["base"],
            formula="M = m * B",
        ),
    )
    result = _grade(
        rubric,
        [_number("m", 10), _number("B", 40), _number("масса", 400)],
    )
    mass = result.checkpoints[1]
    assert result.checkpoints[0].status is StepStatus.INCORRECT
    assert mass.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert mass.method_correct is True
    assert mass.numeric_correct is False
    assert mass.cascade_from == ["base"]
    assert mass.score == 2


def test_ecf_multi_hop_uses_the_carried_value_not_the_reference() -> None:
    rubric = _rubric(
        _numeric("q", "Q", 480, formula="Q = FC/(P - AVC)"),
        _numeric(
            "tr",
            "TR",
            19200,
            score=2,
            depends_on=["q"],
            formula="TR = P * Q",
        ),
        _numeric(
            "tax",
            "T",
            1920,
            score=2,
            depends_on=["tr"],
            formula="T = TR / 10",
        ),
    )
    result = _grade(
        rubric,
        [
            _number("FC", 12000),
            _number("P", 40),
            _number("AVC", 15),
            _number("Q", 300, checkpoint_id="q"),
            _number("TR", 12000, checkpoint_id="tr"),
            _number("T", 1200, checkpoint_id="tax"),
        ],
        [ExtractedFormula(checkpoint_id="q", expression="Q = FC/P")],
    )
    quantity, revenue, tax = result.checkpoints
    assert quantity.numeric_correct is False
    assert quantity.formula_correct is False
    assert revenue.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert revenue.cascade_from == ["q"]
    assert revenue.score == 2
    assert tax.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert tax.cascade_from == ["tr"]
    assert tax.score == 2
    assert tax.numeric_correct is False


def test_ecf_keeps_the_dependency_when_the_quantity_name_is_reused() -> None:
    rubric = _rubric(
        _numeric("be", "Q", 480),
        _numeric(
            "target",
            "Q",
            680,
            score=2,
            depends_on=["be"],
            formula="Q_target = Q + 200",
        ),
    )
    result = _grade(
        rubric,
        [
            _number("Q", 460, checkpoint_id="be"),
            _number("Q", 660, checkpoint_id="target"),
        ],
    )
    target = result.checkpoints[1]
    assert result.checkpoints[0].status is StepStatus.INCORRECT
    assert target.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert target.cascade_from == ["be"]
    assert target.score == 2
    assert target.numeric_correct is False


def test_ecf_replaces_a_reference_baked_into_a_numeric_formula() -> None:
    rubric = _rubric(
        _numeric("wage", "W", 30),
        _numeric("employment", "L", 80, depends_on=["wage"]),
        _numeric(
            "fund",
            "изменение фонда оплаты",
            -800,
            depends_on=["wage", "employment"],
            formula="изменение фонда оплаты = 40*40 - 30*80",
        ),
    )
    result = _grade(
        rubric,
        [
            _number("W", 30, checkpoint_id="wage"),
            _number("L", 70, checkpoint_id="employment"),
            _number("изменение фонда оплаты", -500, checkpoint_id="fund"),
        ],
    )
    fund = result.checkpoints[2]
    assert result.checkpoints[1].status is StepStatus.INCORRECT
    assert fund.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert fund.method_correct is True
    assert fund.numeric_correct is False
    assert fund.cascade_from == ["employment"]
    assert fund.score == 1


def test_ecf_does_not_rewrite_a_coefficient_of_a_symbol() -> None:
    rubric = _rubric(
        _numeric("price", "P", 2),
        _numeric(
            "quantity",
            "Q",
            96,
            score=2,
            depends_on=["price"],
            formula="Q = 100 - 2*P",
        ),
    )
    carried = _grade(
        rubric,
        [_number("P", 5, checkpoint_id="price"), _number("Q", 90, checkpoint_id="quantity")],
    )
    assert carried.checkpoints[1].status is StepStatus.METHODOLOGICALLY_CORRECT
    assert carried.checkpoints[1].score == 2
    assert carried.checkpoints[1].cascade_from == ["price"]

    # 100 - 5*5 = 75 would be the result of rewriting the slope. 75 is not credit.
    not_carried = _grade(
        rubric,
        [_number("P", 5, checkpoint_id="price"), _number("Q", 75, checkpoint_id="quantity")],
    )
    assert not_carried.checkpoints[1].status is StepStatus.INCORRECT
    assert not_carried.checkpoints[1].cascade_from == []


def test_ecf_zero_policy_scores_a_carried_symbol_mismatch_as_zero() -> None:
    rubric = _rubric(
        _numeric("base", "B", 50),
        _numeric("mass", "масса", 500, depends_on=["base"], formula="M = m * B"),
    )
    result = _grade(
        rubric,
        [_number("m", 10), _number("B", 40), _number("масса", 400)],
        ecf_policy=ZERO,
    )
    mass = result.checkpoints[1]
    assert mass.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert mass.score == 0
    assert mass.cascade_from == ["base"]


def _economics_case(name: str) -> dict:
    path = Path(__file__).resolve().parent / "fixtures" / "economics" / name
    return json.loads(path.read_text(encoding="utf-8"))


def _case_submission(case: dict, submission_id: str) -> dict:
    return next(item for item in case["submissions"] if item["id"] == submission_id)


def test_economics_fixture_alternatives_keep_the_numeric_score() -> None:
    costs = _economics_case("costs.json")
    afc = _case_submission(costs, "afc_plus_avc")
    costs_rubric = Rubric.model_validate(costs["rubric"])
    ac = costs_rubric.checkpoints[1].model_copy(
        update={"alternative_formulas": ["AC = AFC + AVC", "AC = TC/Q"]}
    )
    costs_rubric.checkpoints[1] = ac
    afc_normalized = NormalizedSubmission.model_validate(afc["normalized"])
    afc_normalized.formulas.append(
        ExtractedFormula(checkpoint_id="ac", expression="AC = AFC + AVC")
    )
    afc_normalized.formulas.append(
        ExtractedFormula(checkpoint_id="mc", expression="MC = dVC/dQ")
    )
    graded = grade_deterministic(
        rubric=costs_rubric,
        normalized=afc_normalized,
        tolerance_abs=costs["tolerance_abs"],
        tolerance_rel=costs["tolerance_rel"],
        ecf_policy=ECFPolicy(costs["ecf_policy"]),
    )
    by_id = {row.checkpoint_id: row for row in graded.checkpoints}
    assert by_id["tc"].status is StepStatus.CORRECT
    assert by_id["tc"].score == 2
    assert by_id["ac"].status is StepStatus.CORRECT
    assert by_id["ac"].score == 2
    assert by_id["ac"].formula_correct is True
    assert by_id["mc"].status is StepStatus.CORRECT
    assert by_id["mc"].score == 2
    assert by_id["split"].status is StepStatus.CORRECT

    without_ac_number = afc_normalized.model_copy(deep=True)
    without_ac_number.numbers = [
        number for number in without_ac_number.numbers if number.quantity != "AC"
    ]
    without_ac_number.numbers.extend(
        [
            _number("AFC", 12.5, unit="руб."),
            _number("AVC", 10, unit="руб."),
        ]
    )
    recovered = grade_deterministic(
        rubric=costs_rubric,
        normalized=without_ac_number,
        tolerance_abs=costs["tolerance_abs"],
        tolerance_rel=costs["tolerance_rel"],
        ecf_policy=ECFPolicy(costs["ecf_policy"]),
    )
    recovered_ac = next(row for row in recovered.checkpoints if row.checkpoint_id == "ac")
    assert recovered_ac.status is StepStatus.CORRECT
    assert recovered_ac.score == 2

    elasticity = _economics_case("elasticity.json")
    percent = _case_submission(elasticity, "percent_method")
    elasticity_rubric = Rubric.model_validate(elasticity["rubric"])
    ed = elasticity_rubric.checkpoints[2].model_copy(
        update={"alternative_formulas": ["E_d = (dQ/Q)/(dP/P)", "E_d = (dQ/dP)*(P/Q)"]}
    )
    elasticity_rubric.checkpoints[2] = ed
    percent_normalized = NormalizedSubmission.model_validate(percent["normalized"])
    percent_normalized.formulas.append(
        ExtractedFormula(checkpoint_id="ed", expression="E_d = (dQ/Q)/(dP/P)")
    )
    percent_grade = grade_deterministic(
        rubric=elasticity_rubric,
        normalized=percent_normalized,
        tolerance_abs=elasticity["tolerance_abs"],
        tolerance_rel=elasticity["tolerance_rel"],
        ecf_policy=ECFPolicy(elasticity["ecf_policy"]),
    )
    ed_row = next(row for row in percent_grade.checkpoints if row.checkpoint_id == "ed")
    definition = next(row for row in percent_grade.checkpoints if row.checkpoint_id == "definition")
    assert ed_row.status is StepStatus.CORRECT
    assert ed_row.score == 2
    assert ed_row.formula_correct is True
    assert definition.status is StepStatus.CORRECT
    assert definition.score == 2

    bare = percent_normalized.model_copy(deep=True)
    bare.formulas = [
        item for item in bare.formulas if item.checkpoint_id != "ed"
    ]
    bare.formulas.append(ExtractedFormula(checkpoint_id="ed", expression="E_d = -0.5"))
    coupled = grade_deterministic(
        rubric=elasticity_rubric,
        normalized=bare,
        tolerance_abs=elasticity["tolerance_abs"],
        tolerance_rel=elasticity["tolerance_rel"],
        ecf_policy=ECFPolicy(elasticity["ecf_policy"]),
        numeric_formula_policy=NumericFormulaPolicy.REQUIRE_FORMULA,
    )
    coupled_ed = next(row for row in coupled.checkpoints if row.checkpoint_id == "ed")
    assert coupled_ed.numeric_correct is True
    assert coupled_ed.formula_correct is False
    assert coupled_ed.status is StepStatus.PARTIAL
    assert coupled_ed.score == 1

    npv = _economics_case("npv.json")
    annuity = _case_submission(npv, "annuity_factor")
    npv_rubric = Rubric.model_validate(npv["rubric"])
    npv_step = npv_rubric.checkpoints[3].model_copy(
        update={
            "alternative_formulas": ["NPV = -1000 + 600*(1/(1+r) + 1/(1+r)**2)"],
        }
    )
    npv_rubric.checkpoints[3] = npv_step
    annuity_normalized = NormalizedSubmission.model_validate(annuity["normalized"])
    annuity_normalized.formulas.append(
        ExtractedFormula(
            checkpoint_id="npv",
            expression="NPV = -1000 + 600*(1/(1+r) + 1/(1+r)**2)",
        )
    )
    annuity_grade = grade_deterministic(
        rubric=npv_rubric,
        normalized=annuity_normalized,
        tolerance_abs=npv["tolerance_abs"],
        tolerance_rel=npv["tolerance_rel"],
        ecf_policy=ECFPolicy(npv["ecf_policy"]),
    )
    npv_row = next(row for row in annuity_grade.checkpoints if row.checkpoint_id == "npv")
    assert npv_row.status is StepStatus.CORRECT
    assert npv_row.score == 2
    assert npv_row.formula_correct is True

    surplus = _economics_case("consumer_surplus.json")
    integral = _case_submission(surplus, "integral")
    surplus_rubric = Rubric.model_validate(surplus["rubric"])
    integral_normalized = NormalizedSubmission.model_validate(integral["normalized"])
    integral_normalized.formulas.append(
        ExtractedFormula(
            checkpoint_id="cs",
            expression="CS = Integral(60 - 3*q, (q, 0, Q))",
        )
    )
    integral_grade = grade_deterministic(
        rubric=surplus_rubric,
        normalized=integral_normalized,
        tolerance_abs=surplus["tolerance_abs"],
        tolerance_rel=surplus["tolerance_rel"],
        ecf_policy=ECFPolicy(surplus["ecf_policy"]),
    )
    cs_row = next(row for row in integral_grade.checkpoints if row.checkpoint_id == "cs")
    assert cs_row.status is StepStatus.CORRECT
    assert cs_row.score == 2
    assert cs_row.numeric_correct is True


def test_missing_number_scores_zero_without_raising() -> None:
    result = _grade(_rubric(_numeric("q", "Q", 10)), numbers=[])
    assert result.checkpoints[0].status is StepStatus.INCORRECT
    assert result.checkpoints[0].score == 0
    assert result.checkpoints[0].numeric_correct is False


def test_rearranged_and_closed_forms_are_the_same_relation() -> None:
    cases = [
        ("5*w + h = 45", "w = 9 - h/5"),
        ("w = 9 - h/5", "h = 45 - 5*w"),
        ("9 - h/5 = w", "2*(5*w + h - 45) = 0"),
        ("P = 20 - 3*Q", "Q = (20 - P)/3"),
        ("P = 20 - 3*Q", "3*Q + P = 20"),
        ("m = (1 + c)/(rr + e + c)", "m*(rr + e + c) = 1 + c"),
        ("m = (1 + c)/(rr + e + c)", "(1 + c)/(rr + e + c)"),
        ("m = (1 + c)/(rr + e + c)", "m = (1 + c)/(rr + e + c)"),
        ("4*r_1 + r_2 = 8", "r1 = 2 - r₂/4"),
        ("m = (1 + c)/(rr + e + c)", "m = (1+c)/(rr+e+c) = 5"),
    ]
    for expected, student in cases:
        result = _grade(
            _rubric(_formula("relation", expected)),
            formulas=[ExtractedFormula(expression=student)],
        )
        row = result.checkpoints[0]
        assert row.status is StepStatus.CORRECT, student
        assert row.formula_correct is True

    rejected = [
        ("w = 9 - h/5", "w = 9 - h/4"),
        ("P = 20 - 3*Q", "Q*(P - 20 + 3*Q) = 0"),
        ("m = (1 + c)/(rr + e + c)", "m = (1 + c)/rr"),
        ("MR = MC", "MC"),
    ]
    for expected, student in rejected:
        result = _grade(
            _rubric(_formula("relation", expected)),
            formulas=[ExtractedFormula(expression=student)],
        )
        assert result.checkpoints[0].formula_correct is False, student
        assert result.checkpoints[0].score == 0


def test_equivalent_formula_counts_from_another_checkpoint() -> None:
    rubric = _rubric(
        _formula("reaction", "5*w + h = 45"),
        _numeric("hours", "h", 15, score=1),
    )
    result = _grade(
        rubric,
        [_number("h", 15)],
        [ExtractedFormula(checkpoint_id="hours", expression="w = 9 - h/5")],
    )
    assert result.checkpoints[0].status is StepStatus.CORRECT
    assert result.checkpoints[0].formula_correct is True
    assert result.checkpoints[0].score == 1

    wrong = _grade(
        rubric,
        [_number("h", 15)],
        [ExtractedFormula(checkpoint_id="reaction", expression="w = 9 - h/4")],
    )
    assert wrong.checkpoints[0].status is StepStatus.INCORRECT
    assert wrong.checkpoints[0].formula_correct is False


def test_chain_equality_fills_both_solved_values() -> None:
    rubric = _rubric(
        Checkpoint(
            id="pair",
            title="pair",
            type=CheckpointType.NUMERIC,
            max_score=2,
            expected_values=[
                ExpectedValue(quantity="v1", value=4),
                ExpectedValue(quantity="v2", value=4),
            ],
            expected_formula="v1 = v2",
        )
    )
    result = _grade(
        rubric,
        formulas=[ExtractedFormula(checkpoint_id="pair", expression="v1 = v2 = 4")],
    )
    row = result.checkpoints[0]
    assert row.status is StepStatus.CORRECT
    assert row.score == 2
    assert row.numeric_correct is True

    kept = _grade(
        rubric,
        [_number("v1", 9, checkpoint_id="pair"), _number("v2", 4, checkpoint_id="pair")],
        [ExtractedFormula(checkpoint_id="pair", expression="v1 = v2 = 4")],
    )
    assert kept.checkpoints[0].status is StepStatus.PARTIAL
    assert kept.checkpoints[0].numeric_correct is False


def test_stated_direction_matches_a_signed_change() -> None:
    rubric = _rubric(_numeric("delta", "delta", -40, score=2))
    accepted = _grade(
        rubric,
        [_number("delta", 40, raw_text="выпуск сократится на 40")],
    )
    assert accepted.checkpoints[0].status is StepStatus.CORRECT
    assert accepted.checkpoints[0].score == 2
    assert accepted.checkpoints[0].numeric_correct is True

    from_claim = _grade(
        rubric,
        [_number("delta", 40, raw_text="40", checkpoint_id="delta")],
        [],
    )
    # Re-grade with the claim attached. _grade has no claims argument.
    claimed = grade_deterministic(
        rubric=rubric,
        normalized=NormalizedSubmission(
            numbers=[_number("delta", 40, raw_text="40", checkpoint_id="delta")],
            claims=[
                TextualClaim(
                    checkpoint_id="delta",
                    claim="выпуск уменьшится",
                    quote="выпуск уменьшится на 40",
                )
            ],
        ),
        tolerance_abs=None,
        tolerance_rel=None,
        ecf_policy=FULL,
    )
    assert claimed.checkpoints[0].status is StepStatus.CORRECT
    assert from_claim.checkpoints[0].status is StepStatus.INCORRECT
    assert from_claim.checkpoints[0].score == 0

    increased = _grade(
        rubric,
        [_number("delta", 40, raw_text="выпуск увеличится на 40")],
    )
    assert increased.checkpoints[0].status is StepStatus.INCORRECT

    negated = _grade(
        rubric,
        [_number("delta", 40, raw_text="выпуск не сократится, а вырастет на 40")],
    )
    assert negated.checkpoints[0].status is StepStatus.INCORRECT

    already_signed = _grade(rubric, [_number("delta", -40, raw_text="-40")])
    assert already_signed.checkpoints[0].status is StepStatus.CORRECT

    other_step = grade_deterministic(
        rubric=rubric,
        normalized=NormalizedSubmission(
            numbers=[_number("delta", 40, raw_text="40", checkpoint_id="delta")],
            claims=[
                TextualClaim(
                    checkpoint_id="other",
                    claim="другая величина сократится",
                    quote="другая величина сократится на 40",
                )
            ],
        ),
        tolerance_abs=None,
        tolerance_rel=None,
        ecf_policy=FULL,
    )
    assert other_step.checkpoints[0].status is StepStatus.INCORRECT

    directed = _number("delta", 40, raw_text="40")
    object.__setattr__(directed, "direction", "decrease")
    from_field = _grade(rubric, [directed])
    assert from_field.checkpoints[0].status is StepStatus.CORRECT
    assert from_field.checkpoints[0].score == 2


def test_stated_decrease_carries_forward_against_the_signed_prediction() -> None:
    rubric = _rubric(
        _numeric("old", "old", 80, score=1),
        _numeric(
            "gap",
            "gap",
            -20,
            score=2,
            depends_on=["old"],
            formula="gap = old - 100",
        ),
    )
    result = _grade(
        rubric,
        [
            _number("old", 50),
            _number("gap", 50, raw_text="величина уменьшится на 50"),
        ],
    )
    assert result.checkpoints[0].status is StepStatus.INCORRECT
    carried = result.checkpoints[1]
    assert carried.status is StepStatus.METHODOLOGICALLY_CORRECT
    assert carried.method_correct is True
    assert carried.numeric_correct is False
    assert carried.cascade_from == ["old"]
    assert carried.score == 2

    listed = rubric.checkpoints[1].model_copy(
        update={"alternative_formulas": ["gap = -(100 - old)"]}
    )
    rubric.checkpoints[1] = listed
    alternative = _grade(
        rubric,
        [
            _number("old", 50),
            _number("gap", 50, raw_text="величина сократится на 50"),
        ],
    )
    assert alternative.checkpoints[1].status is StepStatus.METHODOLOGICALLY_CORRECT
    assert alternative.checkpoints[1].score == 2
