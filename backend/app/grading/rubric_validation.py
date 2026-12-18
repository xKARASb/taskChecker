"""Shared rubric post-validation.

The builder and ``PUT /api/tasks/{task_id}/rubric`` both use these checks:
unique checkpoint ids, ``depends_on`` only earlier and acyclic, sympy-parsable
formulas, and distinct quantity names. The teacher route also requires the
checkpoint scores to sum to the task max score and rejects invalid checkpoint
types. It returns every issue. The builder raises the first structural or
formula message and still repairs drafts before it asks.
"""

import math
from dataclasses import dataclass

from pydantic import ValidationError

from app.grading.contracts import Checkpoint, CheckpointType, Rubric
from app.grading.deterministic import _FormulaError, _parse_formula, quantity_key

_SCORE_TOLERANCE = 1e-6
_TYPES = {item.value for item in CheckpointType}


@dataclass(frozen=True)
class RubricIssue:
    """One post-validation failure. ``path`` is a dotted JSON path."""

    path: str
    message: str


def validate_teacher_rubric(payload: object, *, task_max_score: float) -> list[RubricIssue]:
    """Issues for a teacher-supplied rubric. Empty means it can be stored.

    Does not repair formulas, scores, or quantity names, and does not call a model.
    """

    if not isinstance(payload, dict):
        return [RubricIssue("rubric", "rubric must be a JSON object")]
    issues: list[RubricIssue] = []
    issues.extend(_type_issues(payload))
    issues.extend(_raw_score_issues(payload, task_max_score))
    issues.extend(_raw_formula_issues(payload))
    issues.extend(_raw_quantity_issues(payload))
    parsed = _parsed_checkpoints(payload)
    if parsed is not None:
        issues.extend(structural_issues(parsed))
    try:
        Rubric.model_validate(payload)
    except ValidationError as exc:
        covered = {issue.path for issue in issues}
        for issue in _pydantic_issues(exc):
            if issue.path not in covered:
                issues.append(issue)
    return _dedupe(issues)


def structural_issues(checkpoints: list[Checkpoint]) -> list[RubricIssue]:
    """Unique ids, earlier-only ``depends_on``, and no cycles.

    The first message matches the builder's historical single-error text.
    """

    issues: list[RubricIssue] = []
    ids = [checkpoint.id for checkpoint in checkpoints]
    if len(ids) != len(set(ids)):
        duplicated = sorted({item for item in ids if ids.count(item) > 1})
        issues.append(
            RubricIssue(
                "checkpoints",
                f"checkpoint ids must be unique, duplicated {duplicated}",
            )
        )
    position = {checkpoint.id: index for index, checkpoint in enumerate(checkpoints)}
    for index, checkpoint in enumerate(checkpoints):
        path = f"checkpoints[{index}].depends_on"
        for dependency in _clean_labels(checkpoint.depends_on):
            if dependency == checkpoint.id:
                issues.append(RubricIssue(path, f"{checkpoint.id} depends on itself"))
                continue
            dependency_index = position.get(dependency)
            own_index = position[checkpoint.id]
            if dependency_index is None or dependency_index >= own_index:
                issues.append(
                    RubricIssue(
                        path,
                        (
                            f"{checkpoint.id}: depends_on must name earlier checkpoints only "
                            f"(no forward references or cycles), unknown {[dependency]}"
                        ),
                    )
                )
        if _has_cycle(checkpoint.id, checkpoints):
            issues.append(RubricIssue(path, f"{checkpoint.id}: depends_on contains a cycle"))
    return issues


def formula_issues(checkpoints: list[Checkpoint]) -> list[RubricIssue]:
    """Formulas sympy cannot parse. Blank formulas are allowed."""

    payload = {"checkpoints": [checkpoint.model_dump() for checkpoint in checkpoints]}
    return _raw_formula_issues(payload)


def _type_issues(payload: dict[str, object]) -> list[RubricIssue]:
    checkpoints = payload.get("checkpoints")
    if not isinstance(checkpoints, list) or not checkpoints:
        return [RubricIssue("checkpoints", "checkpoints must be a non-empty list")]
    issues: list[RubricIssue] = []
    for index, item in enumerate(checkpoints):
        if not isinstance(item, dict):
            issues.append(RubricIssue(f"checkpoints[{index}]", "checkpoint must be an object"))
            continue
        if item.get("type") not in _TYPES:
            issues.append(
                RubricIssue(
                    f"checkpoints[{index}].type",
                    "type must be numeric, formula, economic_logic, or hybrid",
                )
            )
    return issues


def _raw_score_issues(payload: dict[str, object], task_max_score: float) -> list[RubricIssue]:
    checkpoints = payload.get("checkpoints")
    if not isinstance(checkpoints, list):
        return []
    total = 0.0
    for item in checkpoints:
        if not isinstance(item, dict):
            return []
        score = item.get("max_score")
        if isinstance(score, bool) or not isinstance(score, int | float):
            return []
        if not math.isfinite(score):
            return []
        total += float(score)
    rubric_max = payload.get("max_score")
    mismatch = abs(total - task_max_score) > _SCORE_TOLERANCE
    if (
        not isinstance(rubric_max, bool)
        and isinstance(rubric_max, int | float)
        and math.isfinite(float(rubric_max))
    ):
        mismatch = mismatch or abs(float(rubric_max) - task_max_score) > _SCORE_TOLERANCE
    if not mismatch:
        return []
    return [
        RubricIssue(
            "max_score",
            "checkpoint scores must sum to the task max_score",
        )
    ]


def _raw_formula_issues(payload: dict[str, object]) -> list[RubricIssue]:
    checkpoints = payload.get("checkpoints")
    if not isinstance(checkpoints, list):
        return []
    issues: list[RubricIssue] = []
    for index, item in enumerate(checkpoints):
        if not isinstance(item, dict):
            continue
        checkpoint_id = item.get("id")
        owner = checkpoint_id if isinstance(checkpoint_id, str) and checkpoint_id else str(index)
        formula = item.get("expected_formula")
        if isinstance(formula, str) and formula.strip():
            issue = _formula_issue(
                owner,
                "expected_formula",
                formula,
                f"checkpoints[{index}].expected_formula",
            )
            if issue is not None:
                issues.append(issue)
        alternatives = item.get("alternative_formulas")
        if not isinstance(alternatives, list):
            continue
        for alt_index, alternative in enumerate(alternatives):
            if not isinstance(alternative, str) or not alternative.strip():
                continue
            issue = _formula_issue(
                owner,
                "alternative_formulas",
                alternative,
                f"checkpoints[{index}].alternative_formulas[{alt_index}]",
            )
            if issue is not None:
                issues.append(issue)
    return issues


def _formula_issue(owner: str, label: str, text: str, path: str) -> RubricIssue | None:
    try:
        _parse_formula(text)
    except _FormulaError as exc:
        return RubricIssue(path, f"{owner}: {label} is not sympy-parsable ({exc})")
    return None


def _raw_quantity_issues(payload: dict[str, object]) -> list[RubricIssue]:
    checkpoints = payload.get("checkpoints")
    if not isinstance(checkpoints, list):
        return []
    issues: list[RubricIssue] = []
    seen: dict[str, str] = {}
    for index, item in enumerate(checkpoints):
        if not isinstance(item, dict):
            continue
        values = item.get("expected_values")
        if not isinstance(values, list):
            continue
        for value_index, expected in enumerate(values):
            if not isinstance(expected, dict):
                continue
            name = expected.get("quantity")
            if not isinstance(name, str):
                continue
            path = f"checkpoints[{index}].expected_values[{value_index}].quantity"
            key = quantity_key(name)
            if key == "":
                issues.append(RubricIssue(path, "quantity name must not be empty"))
                continue
            previous = seen.get(key)
            if previous is not None:
                issues.append(
                    RubricIssue(
                        path,
                        f"quantity name {name!r} is not distinct from {previous!r}",
                    )
                )
                continue
            seen[key] = name
    return issues


def _parsed_checkpoints(payload: dict[str, object]) -> list[Checkpoint] | None:
    raw = payload.get("checkpoints")
    if not isinstance(raw, list) or not raw:
        return None
    parsed: list[Checkpoint] = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        try:
            parsed.append(Checkpoint.model_validate(item))
        except ValidationError:
            return None
    return parsed


def _pydantic_issues(exc: ValidationError) -> list[RubricIssue]:
    issues: list[RubricIssue] = []
    for error in exc.errors():
        loc = error.get("loc", ())
        message = str(error.get("msg", "invalid rubric"))
        issues.append(RubricIssue(_path(loc if isinstance(loc, tuple) else ()), message))
    return issues


def _path(loc: tuple[object, ...]) -> str:
    if not loc:
        return "rubric"
    pieces: list[str] = []
    for part in loc:
        if isinstance(part, int):
            if pieces:
                pieces[-1] = f"{pieces[-1]}[{part}]"
            else:
                pieces.append(f"[{part}]")
        else:
            pieces.append(str(part))
    return ".".join(pieces)


def _dedupe(issues: list[RubricIssue]) -> list[RubricIssue]:
    unique: list[RubricIssue] = []
    seen: set[tuple[str, str]] = set()
    for issue in issues:
        key = (issue.path, issue.message)
        if key in seen:
            continue
        seen.add(key)
        unique.append(issue)
    return unique


def _clean_labels(labels: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for label in labels:
        text = label.strip()
        if text == "" or text in seen:
            continue
        seen.add(text)
        cleaned.append(text)
    return cleaned


def _has_cycle(start: str, checkpoints: list[Checkpoint]) -> bool:
    """Defensive walk. Edges that point only at earlier ids are a DAG."""

    by_id = {checkpoint.id: checkpoint for checkpoint in checkpoints}
    visiting: set[str] = set()
    visited: set[str] = set()

    def walk(checkpoint_id: str) -> bool:
        if checkpoint_id in visiting:
            return True
        if checkpoint_id in visited or checkpoint_id not in by_id:
            return False
        visiting.add(checkpoint_id)
        for dependency in by_id[checkpoint_id].depends_on:
            if walk(dependency):
                return True
        visiting.remove(checkpoint_id)
        visited.add(checkpoint_id)
        return False

    return walk(start)
