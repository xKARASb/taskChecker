"""Stage 3A. Deterministic checks. No LLM, no network.

Compare numeric and formula checkpoints to the normalized submission.

Tolerance, per checkpoint: use the checkpoint override when it is not None,
otherwise the task value. A None bound is not applied. When both absolute and
relative bounds apply, the value passes if it is inside either bound (the wider
one). When neither bound applies, require an exact match (float noise only).

Numeric compare uses ``normalized_value``. Units are not read out of the
student prose. If the structured unit still differs from the expected unit
(percent vs fraction, тыс./млн руб. vs руб.), the value is converted before
the tolerance check. A normalized value that was already rescaled
(``normalized_value != value``) with no ``normalized_unit`` is treated as
canonical, so a finished normalizer is not converted twice.

Formula compare is sympy equivalence of the student expression and
``expected_formula`` or any ``alternative_formulas`` entry, after economics
notation is aligned, not a raw string match. Two equations match when they
define the same relation: rearranged, solved for a variable, cleared of a
denominator, or scaled by a nonzero constant (``w = 9 - h/5`` and
``5*w + h = 45``, or a closed form and the same form multiplied through).
Indexed names ``q_1`` and ``q₁`` are the same symbol as ``q1``. A formula
written on another checkpoint still counts when it is that relation. Parsing
builds sympy nodes directly and never calls ``eval``.

Signed changes: a positive magnitude matches the opposite signed target when
the normalized number states the direction. An explicit field
(``direction``, ``change_direction``, ``sign``, ``delta_sign``,
``verbal_direction``) wins when a parallel normalizer provides one; otherwise
the sign is read from ``raw_text`` and from claims on the same step
(«уменьшится» / «сократится на 40» against ``-40``). With no direction, the
number is compared as stored.

``numeric_formula_policy=award_value`` (the default): when every expected
value of a checkpoint is reached, that checkpoint keeps its full deterministic
score even if the written formula is not the expected form. A missing extracted
number can be read from a student equation that evaluates to it (``AC = AFC +
AVC`` with those values present, or ``E_d = -0.5``). ``require_formula`` keeps
the older blend, where a checked formula is one more part that can lower the
score. Formula-only checkpoints still need a matching formula under both
policies. An explicit extracted number is never replaced by a formula.

Error carried forward: walk checkpoints in rubric order. If a dependency is
numerically wrong, evaluate this step's expected formula (and any listed
alternative) on the student's own earlier values — the numbers measured for
``depends_on`` quantities, not the reference values. That includes a multi-hop
chain and a dependency whose own number came from a wrong formula. A later
checkpoint that reuses a quantity name does not overwrite the dependency's
value. When the formula defines a different symbol than ``expected_values``,
the defined symbol's value is still this step's result. When a dependency's
reference number was baked into an otherwise numeric formula, and that
quantity is not already a symbol in the formula, the student's number replaces
that reference. If the student's result matches, set ``method_correct=True``,
``numeric_correct=False``, ``status=methodologically_correct`` (the ECF
outcome), and ``cascade_from`` to those dependency ids. ``ecf_policy=full_score``
awards ``deterministic_points``. ``ecf_policy=zero`` awards 0. Do not award
logic points here; those stay with Stage 3B. ``max_score`` on each result is
``deterministic_points(checkpoint)``.

Economic-logic checkpoints still get a result row with score 0 and status
``skipped`` so Stage 4 can zip by checkpoint id.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sympy import (
    Abs,
    Expr,
    Float,
    Integer,
    Symbol,
    cancel,
    exp,
    fraction,
    log,
    simplify,
    solve,
    sqrt,
    together,
)

from app.grading.contracts import (
    Checkpoint,
    CheckpointDeterministicResult,
    CheckpointType,
    DeterministicResult,
    ECFPolicy,
    ExpectedValue,
    ExtractedFormula,
    ExtractedNumber,
    NormalizedSubmission,
    NumericFormulaPolicy,
    Rubric,
    StepStatus,
    TextualClaim,
    deterministic_points,
)

_EXACT_ABS = 1e-9
_MAX_FORMULA_LEN = 500
_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_DIRECTION_ATTRS = (
    "direction",
    "change_direction",
    "sign",
    "delta_sign",
    "verbal_direction",
)
_DECREASE_RE = re.compile(
    r"(?<![\w])(?:"
    r"уменьш|сократ|сниз|сниж|упад|упал|паден|пониж|спад|"
    r"decrease|declin|fell|falling|drop|reduc"
    r")\w*(?![\w])",
    re.IGNORECASE,
)
_INCREASE_RE = re.compile(
    r"(?<![\w])(?:"
    r"увелич|вырас|возраст|повыс|прирост|increase|rose|risen|grew|growing"
    r")\w*(?![\w])",
    re.IGNORECASE,
)
_NEGATION_RE = re.compile(r"(?:не|not)\s+$", re.IGNORECASE)
_KNOWN_BASE = frozenset(
    {
        "Q",
        "P",
        "L",
        "K",
        "Y",
        "W",
        "TC",
        "TR",
        "FC",
        "VC",
        "AC",
        "AVC",
        "AFC",
        "ATC",
        "MC",
        "MR",
        "AR",
        "MU",
        "MP",
        "AP",
        "TP",
        "MPL",
        "MPK",
        "Q_d",
        "Q_s",
        "E_d",
        "E_s",
        "E_p",
        "E_i",
        "E_c",
        "Profit",
    }
)
# Folded spelling (underscores removed) → canonical symbol.
_ALIASES: dict[str, str] = {
    "q": "Q",
    "p": "P",
    "l": "L",
    "k": "K",
    "y": "Y",
    "w": "W",
    "tc": "TC",
    "tr": "TR",
    "fc": "FC",
    "vc": "VC",
    "ac": "AC",
    "avc": "AVC",
    "afc": "AFC",
    "atc": "ATC",
    "mc": "MC",
    "mr": "MR",
    "ar": "AR",
    "mu": "MU",
    "mp": "MP",
    "ap": "AP",
    "tp": "TP",
    "mpl": "MPL",
    "mpk": "MPK",
    "qd": "Q_d",
    "qs": "Q_s",
    "ed": "E_d",
    "es": "E_s",
    "ep": "E_p",
    "ei": "E_i",
    "ec": "E_c",
    "profit": "Profit",
    "pi": "Profit",
    "π": "Profit",
    "прибыль": "Profit",
    "price": "P",
    "цена": "P",
    "quantity": "Q",
    "количество": "Q",
    "выпуск": "Q",
    "output": "Q",
    "elasticity": "E_d",
    "эластичность": "E_d",
    "эластичностьспроса": "E_d",
    "dq": "dQ",
    "dp": "dP",
    "dy": "dY",
    "dl": "dL",
    "dk": "dK",
    "dtc": "dTC",
    "dtr": "dTR",
    "dfc": "dFC",
    "dvc": "dVC",
    "dmc": "dMC",
    "dmr": "dMR",
}
_PHRASES: tuple[tuple[str, str], ...] = (
    ("эластичность спроса по доходу", "E_i"),
    ("эластичность спроса по цене", "E_d"),
    ("перекрестная эластичность", "E_c"),
    ("эластичность предложения", "E_s"),
    ("эластичность спроса", "E_d"),
    ("средние постоянные издержки", "AFC"),
    ("средние переменные издержки", "AVC"),
    ("средние общие издержки", "ATC"),
    ("предельные издержки", "MC"),
    ("предельный доход", "MR"),
    ("предельный продукт", "MP"),
    ("постоянные издержки", "FC"),
    ("переменные издержки", "VC"),
    ("средние издержки", "AC"),
    ("совокупные издержки", "TC"),
    ("общие издержки", "TC"),
    ("совокупный доход", "TR"),
    ("общий доход", "TR"),
    ("прибыль", "Profit"),
)
_FUNCTIONS = {
    "sqrt": sqrt,
    "log": log,
    "ln": log,
    "exp": exp,
    "abs": Abs,
}
_FUNCTION_NAMES = frozenset(_FUNCTIONS)
_PERCENT_MARKERS = ("％", "%", "процент", "проц", "percent", "pct")
_FRACTION_MARKERS = ("доля", "доли", "fraction")
_RUBLE_SCALES: tuple[tuple[str, float], ...] = (
    ("миллиард", 1e9),
    ("млрд", 1e9),
    ("миллион", 1e6),
    ("млн", 1e6),
    ("тысяч", 1e3),
    ("тыс", 1e3),
    ("копеек", 0.01),
    ("копей", 0.01),
    ("коп", 0.01),
)


@dataclass(frozen=True)
class _Unit:
    dim: str
    scale: float
    raw: str


@dataclass(frozen=True)
class _ParsedFormula:
    expr: Expr
    is_equation: bool
    lhs: Expr | None = None
    rhs: Expr | None = None


class _FormulaError(ValueError):
    pass


def grade_deterministic(
    *,
    rubric: Rubric,
    normalized: NormalizedSubmission,
    tolerance_abs: float | None,
    tolerance_rel: float | None,
    ecf_policy: ECFPolicy,
    numeric_formula_policy: NumericFormulaPolicy = NumericFormulaPolicy.AWARD_VALUE,
) -> DeterministicResult:
    """Score numeric and formula checkpoints, including cascade credit."""

    student_values: dict[str, float] = {}
    for number in normalized.numbers:
        student_values[quantity_key(number.quantity)] = number.normalized_value

    quantity_names = [
        expected.quantity
        for checkpoint in rubric.checkpoints
        for expected in checkpoint.expected_values
    ]
    checkpoints_by_id = {checkpoint.id: checkpoint for checkpoint in rubric.checkpoints}
    measured: dict[str, dict[str, float]] = {}
    rows: list[CheckpointDeterministicResult] = []
    by_id: dict[str, CheckpointDeterministicResult] = {}
    for checkpoint in rubric.checkpoints:
        if checkpoint.type is CheckpointType.ECONOMIC_LOGIC:
            row = _skipped(checkpoint)
        else:
            row = _grade_checkpoint(
                checkpoint,
                normalized=normalized,
                student_values=student_values,
                by_id=by_id,
                checkpoints_by_id=checkpoints_by_id,
                measured=measured,
                quantity_names=quantity_names,
                tolerance_abs=tolerance_abs,
                tolerance_rel=tolerance_rel,
                ecf_policy=ecf_policy,
                numeric_formula_policy=numeric_formula_policy,
            )
        rows.append(row)
        by_id[checkpoint.id] = row
    return DeterministicResult(checkpoints=rows)


def quantity_key(name: str) -> str:
    """Canonical economics symbol for a quantity or formula identifier."""

    compact = re.sub(r"\s+", "", name.strip()).translate(_SUBSCRIPTS)
    if compact == "":
        return compact
    folded = compact.casefold().replace("_", "")
    if folded in _ALIASES:
        return _ALIASES[folded]
    kept = compact.casefold()
    if kept in _ALIASES:
        return _ALIASES[kept]
    if len(compact) > 1 and compact[0] in {"d", "D"}:
        rest = quantity_key(compact[1:])
        if rest in _KNOWN_BASE:
            return "d" + rest
    return _collapse_index(compact)


def _collapse_index(name: str) -> str:
    """``q_1`` and ``q1`` name the same indexed variable. ``Q_d`` does not collapse."""

    match = re.fullmatch(r"([A-Za-z]+)_+(\d+)", name)
    if match is None:
        return name
    return match.group(1) + match.group(2)


def _skipped(checkpoint: Checkpoint) -> CheckpointDeterministicResult:
    return CheckpointDeterministicResult(
        checkpoint_id=checkpoint.id,
        status=StepStatus.SKIPPED,
        score=0.0,
        max_score=0.0,
        detail="economic_logic is graded in stage 3B",
    )


def _grade_checkpoint(
    checkpoint: Checkpoint,
    *,
    normalized: NormalizedSubmission,
    student_values: dict[str, float],
    by_id: dict[str, CheckpointDeterministicResult],
    checkpoints_by_id: dict[str, Checkpoint],
    measured: dict[str, dict[str, float]],
    quantity_names: list[str],
    tolerance_abs: float | None,
    tolerance_rel: float | None,
    ecf_policy: ECFPolicy,
    numeric_formula_policy: NumericFormulaPolicy,
) -> CheckpointDeterministicResult:
    points = deterministic_points(checkpoint)
    abs_tol, rel_tol = _tolerances(checkpoint, tolerance_abs, tolerance_rel)
    # Snapshot before this step's own answer overwrites a quantity name shared
    # with an earlier checkpoint.
    prior_values = dict(student_values)
    measurements = _measurements(
        checkpoint,
        normalized.numbers,
        normalized.formulas,
        normalized.claims,
        student_values,
        abs_tol,
        rel_tol,
        numeric_formula_policy,
    )
    measured[checkpoint.id] = {
        quantity_key(item.quantity): item.student
        for item in measurements
        if item.student is not None
    }
    for item in measurements:
        if item.student is not None:
            student_values[quantity_key(item.quantity)] = item.student

    formula_ok, formula_checked = _formula_matches(checkpoint, normalized.formulas)
    values_reached = bool(measurements) and all(item.matches_reference for item in measurements)
    checks: list[bool] = [item.matches_reference for item in measurements]
    formula_lowers_score = formula_checked and not (
        numeric_formula_policy is NumericFormulaPolicy.AWARD_VALUE and values_reached
    )
    if formula_lowers_score:
        checks.append(bool(formula_ok))

    dep_wrong = [
        dep_id
        for dep_id in checkpoint.depends_on
        if by_id[dep_id].numeric_correct is False
    ]
    carried_values = dict(prior_values)
    # The step's own answer must not be substituted back into its formula.
    # Dependency values are restored afterwards, including when this step
    # reuses a dependency's quantity name.
    for item in measurements:
        carried_values.pop(quantity_key(item.quantity), None)
    for dep_id in checkpoint.depends_on:
        carried_values.update(measured.get(dep_id, {}))
    ecf = _error_carried_forward(
        checkpoint,
        measurements,
        student_values=carried_values,
        dep_wrong=dep_wrong,
        checkpoints_by_id=checkpoints_by_id,
        measured=measured,
        quantity_names=quantity_names,
        abs_tol=abs_tol,
        rel_tol=rel_tol,
    )

    numeric_correct = _numeric_correct(measurements)
    formula_correct = formula_ok if formula_checked else None
    detail = _detail(measurements, formula_ok if formula_checked else None, ecf, dep_wrong)

    if checkpoint.expected_formula and not checkpoint.expected_values and not formula_checked:
        return CheckpointDeterministicResult(
            checkpoint_id=checkpoint.id,
            status=StepStatus.NEEDS_MANUAL_REVIEW,
            score=0.0,
            max_score=points,
            numeric_correct=None,
            formula_correct=None,
            method_correct=None,
            detail="expected formula could not be parsed",
        )
    if not checks and not checkpoint.expected_values and checkpoint.expected_formula is None:
        return CheckpointDeterministicResult(
            checkpoint_id=checkpoint.id,
            status=StepStatus.NEEDS_MANUAL_REVIEW,
            score=0.0,
            max_score=points,
            detail="nothing to compare",
        )

    if ecf:
        _propagate_signed_carry(
            checkpoint,
            measurements,
            student_values=student_values,
            carried_values=carried_values,
            dep_wrong=dep_wrong,
            checkpoints_by_id=checkpoints_by_id,
            measured=measured,
            quantity_names=quantity_names,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
        )
        score = points if ecf_policy is ECFPolicy.FULL_SCORE else 0.0
        return CheckpointDeterministicResult(
            checkpoint_id=checkpoint.id,
            status=StepStatus.METHODOLOGICALLY_CORRECT,
            score=score,
            max_score=points,
            cascade_from=dep_wrong,
            method_correct=True,
            numeric_correct=False,
            formula_correct=formula_correct,
            detail=detail,
        )

    if checks and all(checks):
        status = StepStatus.CORRECT
        score = points
        method_correct: bool | None = True
    elif any(checks):
        status = StepStatus.PARTIAL
        score = points * (sum(checks) / len(checks))
        method_correct = True if formula_ok else False
    else:
        status = StepStatus.INCORRECT
        score = 0.0
        method_correct = False

    return CheckpointDeterministicResult(
        checkpoint_id=checkpoint.id,
        status=status,
        score=score,
        max_score=points,
        method_correct=method_correct,
        numeric_correct=numeric_correct,
        formula_correct=formula_correct,
        detail=detail,
    )


@dataclass(frozen=True)
class _Measurement:
    quantity: str
    student: float | None
    matches_reference: bool
    matches_prediction: bool
    literal: float | None = None
    direction: int | None = None


def _missing(quantity: str) -> _Measurement:
    return _Measurement(quantity, None, matches_reference=False, matches_prediction=False)


def _measurements(
    checkpoint: Checkpoint,
    numbers: list[ExtractedNumber],
    formulas: list[ExtractedFormula],
    claims: list[TextualClaim],
    student_values: dict[str, float],
    abs_tol: float | None,
    rel_tol: float | None,
    numeric_formula_policy: NumericFormulaPolicy,
) -> list[_Measurement]:
    found: list[_Measurement] = []
    known = dict(student_values)
    for expected in checkpoint.expected_values:
        number = _find_number(checkpoint, expected, numbers)
        student: float | None
        direction: int | None = None
        if number is None:
            student = None
        else:
            student = _in_expected_unit(number, expected)
            if student is not None:
                direction = _stated_direction(number, claims, checkpoint.id)
        if student is None and numeric_formula_policy is NumericFormulaPolicy.AWARD_VALUE:
            student = _value_from_formulas(
                checkpoint,
                expected,
                formulas,
                known,
                abs_tol,
                rel_tol,
            )
            direction = None
        if student is None:
            found.append(_missing(expected.quantity))
            continue
        stored = student
        if (
            direction is not None
            and not _within(student, expected.value, abs_tol, rel_tol)
            and _within(direction * abs(student), expected.value, abs_tol, rel_tol)
        ):
            stored = direction * abs(student)
        known[quantity_key(expected.quantity)] = stored
        found.append(
            _Measurement(
                expected.quantity,
                stored,
                matches_reference=_aligns(student, direction, expected.value, abs_tol, rel_tol),
                matches_prediction=False,
                literal=student,
                direction=direction,
            )
        )
    return found


def _value_from_formulas(
    checkpoint: Checkpoint,
    expected: ExpectedValue,
    formulas: list[ExtractedFormula],
    student_values: dict[str, float],
    abs_tol: float | None,
    rel_tol: float | None,
) -> float | None:
    """Read a missing number from a student equation that assigns that quantity.

    An explicit extracted number is never overwritten. The expected formula is
    not substituted in the student's place: only an expression they wrote.
    """

    key = quantity_key(expected.quantity)
    target = Symbol(key)
    tagged = [item for item in formulas if item.checkpoint_id == checkpoint.id]
    pool = tagged or [item for item in formulas if item.checkpoint_id is None]
    reached: list[float] = []
    for item in formulas:
        chained = _chain_assignments(item.expression)
        if chained is not None and key in chained:
            reached.append(chained[key])
    for item in pool:
        if _chain_assignments(item.expression) is not None:
            continue
        try:
            parsed = _parse_formula(item.expression)
        except _FormulaError:
            continue
        # A bare expression is not an assignment of this quantity. Otherwise
        # "22.5" would fill every missing checkpoint.
        if not parsed.is_equation or target not in parsed.expr.free_symbols:
            continue
        predicted = _predictions(item.expression, student_values, [key])
        for value in predicted.get(key, []):
            reached.append(value)
    if not reached:
        return None
    for value in reached:
        if _within(value, expected.value, abs_tol, rel_tol):
            return value
    return reached[-1]


def _error_carried_forward(
    checkpoint: Checkpoint,
    measurements: list[_Measurement],
    *,
    student_values: dict[str, float],
    dep_wrong: list[str],
    checkpoints_by_id: dict[str, Checkpoint],
    measured: dict[str, dict[str, float]],
    quantity_names: list[str],
    abs_tol: float | None,
    rel_tol: float | None,
) -> bool:
    if not measurements or not dep_wrong or not _accepted_formulas(checkpoint):
        return False
    if all(item.matches_reference for item in measurements):
        return False
    targets = [_formula_symbol(item.quantity) for item in measurements]
    return any(
        _predictions_match(
            measurements,
            formula,
            student_values,
            targets,
            abs_tol,
            rel_tol,
            quantity_names,
        )
        for formula in _formulas_with_carried_literals(
            checkpoint,
            dep_wrong=dep_wrong,
            checkpoints_by_id=checkpoints_by_id,
            measured=measured,
            quantity_names=quantity_names,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
        )
    )


def _formulas_with_carried_literals(
    checkpoint: Checkpoint,
    *,
    dep_wrong: list[str],
    checkpoints_by_id: dict[str, Checkpoint],
    measured: dict[str, dict[str, float]],
    quantity_names: list[str],
    abs_tol: float | None,
    rel_tol: float | None,
) -> list[str]:
    """Accepted formulas, plus copies that swap baked-in dependency results.

    A numeric side sometimes contains the reference value of an earlier
    quantity instead of its symbol (``40*40 - 30*80``). Substituting the
    student's own number is the same evaluation as a symbolic formula. Only a
    fully numeric side is rewritten, and only for a reference value that
    belongs to exactly one dependency quantity.
    """

    formulas = _accepted_formulas(checkpoint)
    pairs = _carried_literal_pairs(
        checkpoint,
        dep_wrong=dep_wrong,
        checkpoints_by_id=checkpoints_by_id,
        measured=measured,
        abs_tol=abs_tol,
        rel_tol=rel_tol,
    )
    if not pairs:
        return formulas
    rewritten: list[str] = []
    seen = set(formulas)
    for formula in formulas:
        if not _rhs_is_numeric(formula, quantity_names):
            continue
        active = [
            (reference, student)
            for reference, student, symbol in pairs
            if not _symbol_in_text(formula, symbol, quantity_names)
        ]
        carried = _transplant_literals(formula, active)
        if carried and carried not in seen:
            seen.add(carried)
            rewritten.append(carried)
    return formulas + rewritten


def _carried_literal_pairs(
    checkpoint: Checkpoint,
    *,
    dep_wrong: list[str],
    checkpoints_by_id: dict[str, Checkpoint],
    measured: dict[str, dict[str, float]],
    abs_tol: float | None,
    rel_tol: float | None,
) -> list[tuple[float, float, str]]:
    wrong = set(dep_wrong)
    references: list[float] = []
    candidates: list[tuple[float, float, str]] = []
    seen_student: dict[str, float] = {}
    for dep_id in checkpoint.depends_on:
        dep = checkpoints_by_id[dep_id]
        got = measured.get(dep_id, {})
        for expected in dep.expected_values:
            key = quantity_key(expected.quantity)
            student = got.get(key)
            if student is None:
                continue
            references.append(expected.value)
            if key in seen_student and _same_literal(student, seen_student[key]):
                # The same reading was reused for a later checkpoint that
                # shares the quantity name. Keep the earlier result only.
                continue
            seen_student.setdefault(key, student)
            if dep_id not in wrong:
                continue
            if _within(student, expected.value, abs_tol, rel_tol):
                continue
            candidates.append((expected.value, student, _formula_symbol(expected.quantity)))
    pairs: list[tuple[float, float, str]] = []
    for reference, student, symbol in candidates:
        clashes = sum(1 for other in references if _same_literal(reference, other))
        if clashes == 1:
            pairs.append((reference, student, symbol))
    return pairs


def _symbol_in_text(formula: str, symbol: str, names: list[str]) -> bool:
    try:
        parsed = _parse_formula(_protect_quantities(formula, names))
    except _FormulaError:
        return False
    return symbol in {str(sym) for sym in parsed.expr.free_symbols}


def _rhs_is_numeric(formula: str, names: list[str]) -> bool:
    try:
        parsed = _parse_formula(_protect_quantities(formula, names))
    except _FormulaError:
        return False
    side = parsed.rhs if parsed.rhs is not None else parsed.expr
    return not side.free_symbols


_LITERAL_RE = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)(?![\w.])")


def _transplant_literals(formula: str, pairs: list[tuple[float, float]]) -> str | None:
    def replace(match: re.Match[str]) -> str:
        if _literal_is_exponent(formula, match.start()):
            return match.group(0)
        value = float(match.group(0))
        hits = [student for reference, student in pairs if _same_literal(value, reference)]
        if len(hits) != 1:
            return match.group(0)
        return _format_number(hits[0])

    rewritten = _LITERAL_RE.sub(replace, formula)
    if rewritten == formula:
        return None
    return rewritten


def _literal_is_exponent(formula: str, start: int) -> bool:
    index = start - 1
    while index >= 0 and formula[index].isspace():
        index -= 1
    return index >= 1 and formula[index] == "*" and formula[index - 1] == "*"


def _same_literal(left: float, right: float) -> bool:
    scale = max(1.0, abs(left), abs(right))
    return abs(left - right) <= 1e-8 * scale


def _format_number(value: float) -> str:
    if abs(value - round(value)) <= 1e-9:
        return str(int(round(value)))
    return f"{value:.12g}"


def _formula_symbol(name: str) -> str:
    """Symbol used inside a parsed formula for a quantity name."""

    return quantity_key(name).replace(",", "").replace(";", "")


def _protect_quantities(formula: str, names: list[str]) -> str:
    """Turn multi-word quantity names into one symbol before parsing."""

    ordered = sorted(
        {name.strip() for name in names if name and name.strip()},
        key=len,
        reverse=True,
    )
    for name in ordered:
        symbol = _formula_symbol(name)
        if symbol == name:
            continue
        formula = re.sub(
            rf"(?<![\w]){re.escape(name)}(?![\w])",
            symbol,
            formula,
            flags=re.IGNORECASE,
        )
    return formula


def _symbol_values(student_values: dict[str, float], names: list[str]) -> dict[str, float]:
    values = dict(student_values)
    for key, value in student_values.items():
        values[_formula_symbol(key)] = value
    for name in names:
        key = quantity_key(name)
        if key in student_values:
            values[_formula_symbol(name)] = student_values[key]
    return values


def _predictions_match(
    measurements: list[_Measurement],
    formula: str,
    student_values: dict[str, float],
    targets: list[str],
    abs_tol: float | None,
    rel_tol: float | None,
    quantity_names: list[str] | None = None,
) -> bool:
    predicted = _predictions(formula, student_values, targets, quantity_names)
    if not predicted:
        return False
    saw_carried = False
    for item in measurements:
        if item.student is None:
            return False
        key = _formula_symbol(item.quantity)
        options = predicted.get(key, [])
        literal = item.literal if item.literal is not None else item.student
        matches_prediction = literal is not None and any(
            _aligns(literal, item.direction, guess, abs_tol, rel_tol) for guess in options
        )
        if not item.matches_reference and not matches_prediction:
            return False
        if matches_prediction and not item.matches_reference:
            saw_carried = True
    return saw_carried


def _propagate_signed_carry(
    checkpoint: Checkpoint,
    measurements: list[_Measurement],
    *,
    student_values: dict[str, float],
    carried_values: dict[str, float],
    dep_wrong: list[str],
    checkpoints_by_id: dict[str, Checkpoint],
    measured: dict[str, dict[str, float]],
    quantity_names: list[str],
    abs_tol: float | None,
    rel_tol: float | None,
) -> None:
    """Store a worded magnitude as its signed value when that is what carried forward."""

    targets = [_formula_symbol(item.quantity) for item in measurements]
    formulas = _formulas_with_carried_literals(
        checkpoint,
        dep_wrong=dep_wrong,
        checkpoints_by_id=checkpoints_by_id,
        measured=measured,
        quantity_names=quantity_names,
        abs_tol=abs_tol,
        rel_tol=rel_tol,
    )
    for formula in formulas:
        predicted = _predictions(formula, carried_values, targets, quantity_names)
        for item in measurements:
            if item.literal is None or item.direction is None:
                continue
            signed = item.direction * abs(item.literal)
            options = predicted.get(_formula_symbol(item.quantity), [])
            literal_ok = any(_within(item.literal, guess, abs_tol, rel_tol) for guess in options)
            signed_ok = any(_within(signed, guess, abs_tol, rel_tol) for guess in options)
            if signed_ok and not literal_ok:
                student_values[quantity_key(item.quantity)] = signed


def _aligns(
    literal: float,
    direction: int | None,
    target: float,
    abs_tol: float | None,
    rel_tol: float | None,
) -> bool:
    """True when ``literal`` matches ``target``, or its stated direction does."""

    if _within(literal, target, abs_tol, rel_tol):
        return True
    if direction is None or not _finite(literal):
        return False
    return _within(direction * abs(literal), target, abs_tol, rel_tol)


def _stated_direction(
    number: ExtractedNumber,
    claims: list[TextualClaim],
    checkpoint_id: str,
) -> int | None:
    """Direction of a signed change, or None when the number should be read as stored."""

    field = _direction_from_field(number)
    if field is not None:
        return field
    from_raw = _direction_in_text(number.raw_text)
    if from_raw is not None:
        return from_raw
    snippets: list[str] = []
    raw = number.raw_text.strip()
    for claim in claims:
        same_step = claim.checkpoint_id is not None and claim.checkpoint_id in {
            number.checkpoint_id,
            checkpoint_id,
        }
        mentions = bool(raw) and len(raw) >= 2 and (raw in claim.quote or raw in claim.claim)
        if same_step or (number.checkpoint_id is None and mentions):
            snippets.append(claim.claim)
            snippets.append(claim.quote)
    if not snippets:
        return None
    return _direction_in_text("\n".join(snippets))


def _direction_from_field(number: ExtractedNumber) -> int | None:
    values: list[object] = []
    extra = getattr(number, "model_extra", None)
    if isinstance(extra, dict):
        for name in _DIRECTION_ATTRS:
            if name in extra:
                values.append(extra[name])
    fields = getattr(type(number), "model_fields", {})
    for name in _DIRECTION_ATTRS:
        if name in fields:
            values.append(getattr(number, name, None))
        elif name not in fields and hasattr(number, name):
            values.append(getattr(number, name))
    for value in values:
        if value is None:
            continue
        parsed = _direction_token(value)
        if parsed is not None:
            return parsed
    return None


def _direction_token(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if value < 0:
            return -1
        if value > 0:
            return 1
        return None
    text = _fold_ru(str(value).strip())
    if text in {
        "-1",
        "neg",
        "negative",
        "decrease",
        "down",
        "fall",
        "reduction",
        "minus",
        "уменьшение",
        "сокращение",
    }:
        return -1
    if text in {"1", "+1", "pos", "positive", "increase", "up", "rise", "рост", "увеличение"}:
        return 1
    return _direction_in_text(text)


def _direction_in_text(text: str) -> int | None:
    folded = _fold_ru(text)
    decrease = _unnegated(_DECREASE_RE, folded)
    increase = _unnegated(_INCREASE_RE, folded)
    if decrease and increase:
        return None
    if decrease:
        return -1
    if increase:
        return 1
    return None


def _unnegated(pattern: re.Pattern[str], text: str) -> bool:
    for match in pattern.finditer(text):
        if _NEGATION_RE.search(text[: match.start()]):
            continue
        return True
    return False


def _fold_ru(text: str) -> str:
    return text.casefold().replace("ё", "е")


def _numeric_correct(measurements: list[_Measurement]) -> bool | None:
    if not measurements:
        return None
    return all(item.matches_reference for item in measurements)


def _detail(
    measurements: list[_Measurement],
    formula_ok: bool | None,
    ecf: bool,
    dep_wrong: list[str],
) -> str:
    parts: list[str] = []
    if ecf:
        parts.append("error carried forward from " + ", ".join(dep_wrong))
    missing = [item.quantity for item in measurements if item.student is None]
    if missing:
        parts.append("missing " + ", ".join(missing))
    wrong = [
        item.quantity
        for item in measurements
        if item.student is not None and not item.matches_reference and not ecf
    ]
    if wrong:
        parts.append("off " + ", ".join(wrong))
    if formula_ok is True:
        parts.append("formula matches")
    elif formula_ok is False:
        parts.append("formula differs")
    return "; ".join(parts)


def _tolerances(
    checkpoint: Checkpoint,
    task_abs: float | None,
    task_rel: float | None,
) -> tuple[float | None, float | None]:
    abs_tol = task_abs if checkpoint.tolerance_abs is None else checkpoint.tolerance_abs
    rel_tol = task_rel if checkpoint.tolerance_rel is None else checkpoint.tolerance_rel
    return abs_tol, rel_tol


def _within(got: float, expected: float, abs_tol: float | None, rel_tol: float | None) -> bool:
    if not _finite(got) or not _finite(expected):
        return False
    diff = abs(got - expected)
    if abs_tol is None and rel_tol is None:
        return diff <= _EXACT_ABS * max(1.0, abs(expected))
    if abs_tol is not None and _within_bound(diff, abs_tol):
        return True
    if rel_tol is not None and _within_bound(diff, rel_tol * abs(expected)):
        return True
    return False


def _within_bound(diff: float, bound: float) -> bool:
    if bound < 0:
        return False
    if bound == 0:
        return diff <= _EXACT_ABS
    return diff <= bound + 1e-12


def _finite(value: float) -> bool:
    return value == value and value not in {float("inf"), float("-inf")}


def _clean_unit(unit: str) -> str:
    return (
        unit.strip()
        .casefold()
        .replace("ё", "е")
        .replace("\u00a0", "")
        .replace(" ", "")
        .replace(".", "")
    )


def _parse_unit(unit: str | None) -> _Unit:
    if unit is None or unit.strip() == "":
        return _Unit("bare", 1.0, "")
    raw = _clean_unit(unit)
    if any(marker in raw for marker in _PERCENT_MARKERS):
        return _Unit("fraction", 0.01, raw)
    if any(marker in raw for marker in _FRACTION_MARKERS):
        return _Unit("fraction", 1.0, raw)
    scale = next((factor for token, factor in _RUBLE_SCALES if token in raw), None)
    ruble = any(token in raw for token in ("руб", "rur", "rub", "₽")) or raw in {"р", "r"}
    if scale is not None or ruble:
        return _Unit("rub", 1.0 if scale is None else scale, raw)
    return _Unit("other", 1.0, raw)


def _convert(value: float, src: _Unit, dst: _Unit) -> float | None:
    if src.dim == "bare" or dst.dim == "bare":
        return value
    if src.dim == "other" or dst.dim == "other":
        if src.raw == dst.raw:
            return value
        return None
    if src.dim != dst.dim:
        return None
    return value * src.scale / dst.scale


def _in_expected_unit(number: ExtractedNumber, expected: ExpectedValue) -> float | None:
    """Rescale ``normalized_value`` into ``expected.unit`` when the unit says so."""

    if number.normalized_unit is not None:
        src_unit: str | None = number.normalized_unit
    elif number.unit is not None and number.normalized_value == number.value:
        src_unit = number.unit
    else:
        src_unit = None
    return _convert(number.normalized_value, _parse_unit(src_unit), _parse_unit(expected.unit))


def _find_number(
    checkpoint: Checkpoint,
    expected: ExpectedValue,
    numbers: list[ExtractedNumber],
) -> ExtractedNumber | None:
    key = quantity_key(expected.quantity)

    def same(number: ExtractedNumber) -> bool:
        return quantity_key(number.quantity) == key

    tagged = [
        number for number in numbers if number.checkpoint_id == checkpoint.id and same(number)
    ]
    if tagged:
        return tagged[-1]
    loose = [number for number in numbers if number.checkpoint_id is None and same(number)]
    if loose:
        return loose[-1]
    anywhere = [number for number in numbers if same(number)]
    if len(anywhere) == 1:
        return anywhere[0]
    return None


def _formula_matches(
    checkpoint: Checkpoint,
    formulas: list[ExtractedFormula],
) -> tuple[bool | None, bool]:
    """Return ``(matches, checked)``.

    ``checked`` is false when this checkpoint has no formula to grade. A numeric
    checkpoint uses ``expected_formula`` to judge error carried forward; a written
    formula counts toward its score only when the student actually gave one for
    this step (tagged, or untagged and equivalent). Formula and hybrid checkpoints
    fail the formula check when the student gave nothing equivalent.
    """

    accepted = _parsed_accepted(checkpoint)
    if accepted is None:
        return None, False
    expected_parsed, expected_names = accepted
    if not expected_parsed:
        return None, False
    quantity_names = {quantity_key(item.quantity) for item in checkpoint.expected_values}
    tagged = [item for item in formulas if item.checkpoint_id == checkpoint.id]
    pool = tagged or [item for item in formulas if item.checkpoint_id is None]
    considered = False
    seen = {id(item) for item in pool}
    for item in pool:
        outcome = _consider_formula(
            item,
            expected_parsed,
            expected_names,
            quantity_names,
            require_overlap=not bool(tagged),
        )
        if outcome is None:
            continue
        considered = True
        if outcome:
            return True, True
    # A step with no formula of its own can still match a relation the student
    # wrote under a different checkpoint id. A formula that was graded here and
    # differed stays different.
    if not considered:
        for item in formulas:
            if id(item) in seen:
                continue
            outcome = _consider_formula(
                item,
                expected_parsed,
                expected_names,
                quantity_names,
                require_overlap=False,
            )
            if outcome:
                return True, True
    if checkpoint.type is CheckpointType.NUMERIC and not tagged:
        return None, False
    if considered or checkpoint.type is not CheckpointType.NUMERIC:
        return False, True
    return None, False


def _accepted_formulas(checkpoint: Checkpoint) -> list[str]:
    """``expected_formula`` plus listed alternatives, blanks and duplicates removed."""

    seen: set[str] = set()
    formulas: list[str] = []
    candidates: list[str] = []
    if checkpoint.expected_formula and checkpoint.expected_formula.strip():
        candidates.append(checkpoint.expected_formula.strip())
    for item in checkpoint.alternative_formulas:
        if item and item.strip():
            candidates.append(item.strip())
    for formula in candidates:
        if formula in seen:
            continue
        seen.add(formula)
        formulas.append(formula)
    return formulas


def _parsed_accepted(
    checkpoint: Checkpoint,
) -> tuple[list[_ParsedFormula], set[str]] | None:
    """Parsed accepted formulas.

    ``None`` when ``expected_formula`` itself cannot be parsed, so a formula
    checkpoint still goes to manual review instead of being graded on a
    leftover alternative. Alternatives that do not parse are skipped.
    """

    primary = checkpoint.expected_formula
    if primary is not None and primary.strip():
        try:
            _parse_formula(primary)
        except _FormulaError:
            return None
    parsed: list[_ParsedFormula] = []
    names: set[str] = set()
    for formula in _accepted_formulas(checkpoint):
        try:
            item = _parse_formula(formula)
        except _FormulaError:
            continue
        parsed.append(item)
        names.update(str(sym) for sym in item.expr.free_symbols)
    return parsed, names


def _predictions(
    formula: str,
    student_values: dict[str, float],
    targets: list[str],
    quantity_names: list[str] | None = None,
) -> dict[str, list[float]]:
    """Values of ``targets`` implied by applying ``formula`` to student intermediates.

    The student's own answer for a target is not substituted back in, so a tautology
    cannot mark the step carried-forward. A bare expression (no ``=``) is the
    predicted value of the single target it does not mention. When the formula
    defines some other symbol, that symbol's value is also the prediction for
    the single expected quantity the formula does not name.
    """

    names = quantity_names or []
    if quantity_names is None:
        values = student_values
        protected = formula
    else:
        values = _symbol_values(student_values, names)
        protected = _protect_quantities(formula, names)
    try:
        parsed = _parse_formula(protected)
    except _FormulaError:
        return {}
    out: dict[str, list[float]] = {}
    for target_name in targets:
        target = Symbol(target_name)
        needed = [sym for sym in parsed.expr.free_symbols if sym != target]
        if any(str(sym) not in values for sym in needed):
            continue
        subs = {sym: values[str(sym)] for sym in needed}
        try:
            reduced = parsed.expr.subs(subs)
            if not parsed.is_equation:
                if reduced.free_symbols:
                    continue
                number = _real_float(reduced)
                numbers = [] if number is None else [number]
            elif target not in parsed.expr.free_symbols:
                continue
            else:
                numbers = [
                    number
                    for number in (_real_float(item) for item in _as_list(solve(reduced, target)))
                    if number is not None
                ]
        except Exception:
            continue
        if numbers:
            out[target_name] = numbers
    output, defined = _defined_value(parsed, values)
    # Only the carried-forward path passes quantity names. Reading a missing
    # number from a student equation must not treat an input symbol as the
    # defined output.
    if (
        quantity_names is not None
        and output
        and defined
        and len(targets) == 1
        and targets[0] != output
        and targets[0] not in out
    ):
        out[targets[0]] = defined
    return out


def _defined_value(
    parsed: _ParsedFormula,
    values: dict[str, float],
) -> tuple[str | None, list[float]]:
    """Value of a single symbol defined by one side of an equation."""

    lhs = parsed.lhs
    rhs = parsed.rhs
    if lhs is None or rhs is None:
        return None, []
    if isinstance(rhs, Symbol) and not isinstance(lhs, Symbol):
        lhs, rhs = rhs, lhs
    if not isinstance(lhs, Symbol):
        return None, []
    output = str(lhs)
    needed = [sym for sym in rhs.free_symbols if sym != lhs]
    if any(str(sym) not in values for sym in needed):
        return output, []
    try:
        reduced = rhs.subs({sym: values[str(sym)] for sym in needed})
    except Exception:
        return output, []
    if reduced.free_symbols:
        return output, []
    number = _real_float(reduced)
    if number is None:
        return output, []
    return output, [number]


def _as_list(solutions: object) -> list[object]:
    if isinstance(solutions, list):
        return list(solutions)
    if isinstance(solutions, dict):
        return list(solutions.values())
    return [solutions]


def _real_float(value: object) -> float | None:
    try:
        number = complex(getattr(value, "evalf", lambda: value)())
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if abs(number.imag) > 1e-8 or not _finite(number.real):
        return None
    return float(number.real)


def _consider_formula(
    item: ExtractedFormula,
    expected_parsed: list[_ParsedFormula],
    expected_names: set[str],
    quantity_names: set[str],
    *,
    require_overlap: bool,
) -> bool | None:
    """True when equivalent, False when this expression was graded and differs, None to skip."""

    try:
        parsed = _parse_formula(item.expression)
    except _FormulaError:
        relations = _chain_relations(item.expression)
        if relations and any(
            _equivalent(relation, expected)
            for relation in relations
            for expected in expected_parsed
        ):
            return True
        return False
    names = {str(sym) for sym in parsed.expr.free_symbols}
    if require_overlap and not (names & expected_names or names & quantity_names):
        return None
    if any(_equivalent(parsed, expected) for expected in expected_parsed):
        return True
    return False


def _equivalent(student: _ParsedFormula, expected: _ParsedFormula) -> bool:
    if student.is_equation and expected.is_equation:
        return _same_equation(student.expr, expected.expr)
    if student.is_equation or expected.is_equation:
        equation = student if student.is_equation else expected
        bare = expected.expr if student.is_equation else student.expr
        return _bare_is_closed_form(equation, bare)
    return _is_zero(student.expr - expected.expr)


def _same_equation(left: Expr, right: Expr) -> bool:
    if _is_zero(left - right):
        return True
    cleared_left = _cleared_numerator(left)
    cleared_right = _cleared_numerator(right)
    if _is_zero(cleared_left) and _is_zero(cleared_right):
        return True
    if _is_zero(cleared_left) or _is_zero(cleared_right):
        return False
    return _is_nonzero_constant_ratio(cleared_left, cleared_right)


def _bare_is_closed_form(equation: _ParsedFormula, bare: Expr) -> bool:
    """A solved equation matches the expression on its non-symbol side."""

    if equation.lhs is None or equation.rhs is None or not bare.free_symbols:
        return False
    for solved, other in ((equation.lhs, equation.rhs), (equation.rhs, equation.lhs)):
        if not isinstance(solved, Symbol) or isinstance(other, Symbol):
            continue
        if solved in bare.free_symbols:
            continue
        if _is_zero(bare - other):
            return True
    return False


def _cleared_numerator(expr: Expr) -> Expr:
    try:
        numerator, _denominator = fraction(together(expr))
        return cancel(numerator)
    except Exception:
        return expr


def _is_nonzero_constant_ratio(left: Expr, right: Expr) -> bool:
    try:
        numerator, denominator = fraction(cancel(together(left / right)))
    except Exception:
        return False
    if numerator.free_symbols or denominator.free_symbols:
        return False
    try:
        value = numerator / denominator
    except Exception:
        return False
    return bool(
        getattr(value, "is_number", False)
        and getattr(value, "is_finite", False)
        and value != 0
    )


def _is_zero(expr: Expr) -> bool:
    try:
        simplified = simplify(cancel(together(expr)))
    except Exception:
        return False
    if simplified == 0:
        return True
    try:
        return bool(expr.equals(0))
    except Exception:
        return False


def _parse_formula(text: str) -> _ParsedFormula:
    expression, is_equation, lhs_text, rhs_text = _prepare_formula(text)
    return _ParsedFormula(
        expr=_Parser(expression).parse(),
        is_equation=is_equation,
        lhs=_Parser(lhs_text).parse() if lhs_text is not None else None,
        rhs=_Parser(rhs_text).parse() if rhs_text is not None else None,
    )


def _chain_assignments(text: str) -> dict[str, float] | None:
    """Values implied by ``a = b = 4`` or ``q = (a-c)/((n+1)*b) = 8``.

    Every part equals the same constant. Symbols and one-symbol expressions
    are solved for that constant. A single equation is left to the parser.
    """

    if text.count("=") < 2:
        return None
    parts = _split_top_level(text, "=")
    if len(parts) < 3 or any(part == "" for part in parts):
        return None
    try:
        parsed = [_parse_formula(part) for part in parts]
    except _FormulaError:
        return None
    if any(item.is_equation for item in parsed):
        return None
    constants: list[float] = []
    for item in parsed:
        if item.expr.free_symbols:
            continue
        number = _real_float(item.expr)
        if number is None:
            return None
        constants.append(number)
    if not constants or any(abs(number - constants[0]) > 1e-8 for number in constants[1:]):
        return None
    value = constants[0]
    assigned: dict[str, float] = {}
    for item in parsed:
        if not item.expr.free_symbols:
            continue
        if isinstance(item.expr, Symbol):
            assigned[str(item.expr)] = value
            continue
        if len(item.expr.free_symbols) != 1:
            continue
        sym = next(iter(item.expr.free_symbols))
        try:
            solved = [
                number
                for number in (
                    _real_float(candidate)
                    for candidate in _as_list(solve(item.expr - value, sym))
                )
                if number is not None
            ]
        except Exception:
            continue
        if len(solved) == 1:
            assigned[str(sym)] = solved[0]
    return assigned or None


def _chain_relations(text: str) -> list[_ParsedFormula]:
    """Equations implied by a chain ``a = b = c``, or an empty list when it is not one."""

    if text.count("=") < 2:
        return []
    parts = _split_top_level(text, "=")
    if len(parts) < 3 or any(part == "" for part in parts):
        return []
    relations: list[_ParsedFormula] = []
    for index, left in enumerate(parts):
        for right in parts[index + 1 :]:
            try:
                relations.append(_parse_formula(f"({left})=({right})"))
            except _FormulaError:
                continue
    return relations


def _split_top_level(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char == sep and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    parts.append(text[start:].strip())
    return parts


def _prepare_formula(text: str) -> tuple[str, bool, str | None, str | None]:
    if len(text) > _MAX_FORMULA_LEN:
        raise _FormulaError("formula is too long")
    raw = text.strip().translate(_SUBSCRIPTS)
    if raw == "":
        raise _FormulaError("empty formula")
    if any(char in raw for char in "\"'`@;[]{}\\"):
        raise _FormulaError("unsupported formula syntax")
    rewritten = (
        raw.replace("−", "-")
        .replace("–", "-")
        .replace("—", "-")
        .replace("×", "*")
        .replace("·", "*")
        .replace("∙", "*")
        .replace("÷", "/")
        .replace("²", "**2")
        .replace("³", "**3")
        .replace("π", "Profit")
        .replace("Π", "Profit")
        .replace("^", "**")
    )
    rewritten = re.sub(
        r"(?<![A-Za-zА-Яа-я])[Пπ](?![A-Za-zА-Яа-я])",
        "Profit",
        rewritten,
    )
    for phrase, symbol in _PHRASES:
        rewritten = re.sub(
            rf"(?<![\w]){re.escape(phrase)}(?![\w])",
            symbol,
            rewritten,
            flags=re.IGNORECASE,
        )
    rewritten = re.sub(r"([A-Za-z])_\{([A-Za-z0-9]+)\}", r"\1_\2", rewritten)
    rewritten = rewritten.replace("Δ", "d").replace("∆", "d").replace("δ", "d")
    rewritten = re.sub(r"(?i)delta", "d", rewritten)
    rewritten = re.sub(r"(?<=\d),(?=\d)", ".", rewritten)
    rewritten = rewritten.replace("==", "=").replace(":=", "=")
    if any(char in rewritten for char in "<>≤≥≠!"):
        raise _FormulaError("inequalities are not compared")
    if "__" in rewritten:
        raise _FormulaError("unsupported formula syntax")
    rewritten = re.sub(
        r"\bd\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)",
        lambda match: "d" + quantity_key(match.group(1)),
        rewritten,
    )
    rewritten = _strip_calls(rewritten)
    rewritten = _implicit_multiplication(rewritten)
    if rewritten.count("=") > 1:
        raise _FormulaError("too many equals signs")
    if "=" in rewritten:
        left, right = rewritten.split("=", 1)
        return f"({left})-({right})", True, left, right
    return rewritten, False, None, None


def _strip_calls(text: str) -> str:
    pattern = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*)\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)")

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name.casefold() in _FUNCTION_NAMES:
            return match.group(0)
        key = quantity_key(name)
        if key in _KNOWN_BASE or key in _ALIASES.values():
            return key
        return match.group(0)

    return pattern.sub(replace, text)


def _implicit_multiplication(text: str) -> str:
    out: list[str] = []
    index = 0
    size = len(text)
    while index < size:
        char = text[index]
        if char.isalpha() or char == "_":
            end = index + 1
            while end < size and (text[end].isalnum() or text[end] == "_"):
                end += 1
            token = text[index:end]
            out.append(quantity_key(token))
            if _needs_times(text, end) and token.casefold() not in _FUNCTION_NAMES:
                out.append("*")
            index = end
            continue
        if char.isdigit() or (char == "." and index + 1 < size and text[index + 1].isdigit()):
            end = index + 1
            saw_dot = char == "."
            while end < size and (text[end].isdigit() or (text[end] == "." and not saw_dot)):
                if text[end] == ".":
                    saw_dot = True
                end += 1
            out.append(text[index:end])
            if _needs_times(text, end):
                out.append("*")
            index = end
            continue
        out.append(char)
        if char == ")" and _needs_times(text, index + 1):
            out.append("*")
        index += 1
    return "".join(out)


def _needs_times(text: str, index: int) -> bool:
    while index < len(text) and text[index].isspace():
        index += 1
    if index >= len(text):
        return False
    return text[index].isalnum() or text[index] in {"_", "("}


class _Parser:
    """Recursive-descent parser. Builds sympy nodes and does not call ``eval``."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._n = len(text)
        self._i = 0

    def parse(self) -> Expr:
        expr = self._expr()
        self._skip()
        if self._i != self._n:
            raise _FormulaError("could not parse formula")
        return expr

    def _expr(self) -> Expr:
        self._skip()
        left = self._term()
        while True:
            self._skip()
            if self._peek() == "+":
                self._i += 1
                left = left + self._term()
            elif self._peek() == "-":
                self._i += 1
                left = left - self._term()
            else:
                return left

    def _term(self) -> Expr:
        left = self._unary()
        while True:
            self._skip()
            op = self._peek()
            if op == "*":
                self._i += 1
                left = left * self._unary()
            elif op == "/":
                self._i += 1
                left = left / self._unary()
            else:
                return left

    def _unary(self) -> Expr:
        self._skip()
        if self._peek() == "+":
            self._i += 1
            return self._unary()
        if self._peek() == "-":
            self._i += 1
            # Power binds tighter than unary minus: -2**2 = -(2**2).
            return -self._unary()
        return self._power()

    def _power(self) -> Expr:
        base = self._primary()
        self._skip()
        if self._text.startswith("**", self._i):
            self._i += 2
            return base ** self._unary()
        return base

    def _primary(self) -> Expr:
        self._skip()
        char = self._peek()
        if char == "(":
            self._i += 1
            expr = self._expr()
            self._skip()
            if self._peek() != ")":
                raise _FormulaError("unbalanced parenthesis")
            self._i += 1
            return expr
        if char is not None and (char.isdigit() or char == "."):
            return self._number()
        if char is not None and (char.isalpha() or char == "_"):
            return self._identifier()
        raise _FormulaError("could not parse formula")

    def _number(self) -> Expr:
        start = self._i
        saw_dot = False
        while self._i < self._n:
            char = self._text[self._i]
            if char.isdigit():
                self._i += 1
            elif char == "." and not saw_dot:
                saw_dot = True
                self._i += 1
            else:
                break
        token = self._text[start : self._i]
        if token in {"", "."}:
            raise _FormulaError("could not parse formula")
        if "." in token:
            return Float(token)
        return Integer(int(token))

    def _identifier(self) -> Expr:
        start = self._i
        while self._i < self._n and (self._text[self._i].isalnum() or self._text[self._i] == "_"):
            self._i += 1
        name = self._text[start : self._i]
        if "__" in name:
            raise _FormulaError("unsupported formula syntax")
        self._skip()
        if self._peek() == "(":
            self._i += 1
            arg = self._expr()
            self._skip()
            if self._peek() != ")":
                raise _FormulaError("unbalanced parenthesis")
            self._i += 1
            function = _FUNCTIONS.get(name.casefold())
            if function is None:
                raise _FormulaError("unsupported function")
            return function(arg)
        return Symbol(quantity_key(name))

    def _skip(self) -> None:
        while self._i < self._n and self._text[self._i].isspace():
            self._i += 1

    def _peek(self) -> str | None:
        if self._i >= self._n:
            return None
        return self._text[self._i]
