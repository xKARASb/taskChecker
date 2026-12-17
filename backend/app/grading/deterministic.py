"""Stage 3A. Deterministic checks. No LLM, no network.

Compare numeric and formula checkpoints to the normalized submission.

Tolerance, per checkpoint: use the checkpoint override when it is not None,
otherwise the task value. A None bound is not applied. When both absolute and
relative bounds apply, the value passes if it is inside either bound (the wider
one). When neither bound applies, require an exact match.

Numeric compare uses ``normalized_value`` only. Do not re-parse units here.

Formula compare is sympy equivalence of the student expression and
``expected_formula`` after notation is aligned, not a raw string match.

Error carried forward: walk checkpoints in rubric order. If a dependency is
numerically wrong, but this step's method or formula is right when applied to
the student's own intermediate values, set ``method_correct=True``,
``numeric_correct=False``, ``status=methodologically_correct``, and
``cascade_from`` to those dependency ids. ``ecf_policy=full_score`` awards
``deterministic_points``. ``ecf_policy=zero`` awards 0. Do not award logic
points here; those stay with Stage 3B. ``max_score`` on each result is
``deterministic_points(checkpoint)``.

Economic-logic checkpoints still get a result row with score 0 and status
``skipped`` so Stage 4 can zip by checkpoint id.
"""

from app.grading.contracts import DeterministicResult, ECFPolicy, NormalizedSubmission, Rubric


def grade_deterministic(
    *,
    rubric: Rubric,
    normalized: NormalizedSubmission,
    tolerance_abs: float | None,
    tolerance_rel: float | None,
    ecf_policy: ECFPolicy,
) -> DeterministicResult:
    """Score numeric and formula checkpoints, including cascade credit."""

    raise NotImplementedError("grade_deterministic")
