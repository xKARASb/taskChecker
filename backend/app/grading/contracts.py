"""Strict JSON contracts for every grading stage.

LLM responses and stored rubric/report documents must validate as these models.
Unknown fields are rejected (``extra="forbid"``). On a failed validation
``app.llm.structured.complete_structured`` retries with the validation error,
then returns a fallback flagged ``needs_manual_review`` and no partial score.

Import the ORM row under another name. This module's ``Rubric`` is the document,
not the database row:

    from app.db.models import Rubric as RubricRow
    from app.grading.contracts import Rubric
"""

from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class GradingMode(StrEnum):
    """Whether student feedback may include the reference solution.

    ``practice`` hides the full reference (homework / practice).
    ``exam`` may reveal it (exam or post-deadline). The arbiter reads this flag.
    """

    PRACTICE = "practice"
    EXAM = "exam"


class ECFPolicy(StrEnum):
    """Score for step N+1 when N is wrong but N+1's method is applied to the student's own value.

    Default is ``full_score``: methodological credit is not zeroed by an earlier slip.
    ``zero`` withholds that credit. There is no partial factor in this contract.
    """

    FULL_SCORE = "full_score"
    ZERO = "zero"


class NumericFormulaPolicy(StrEnum):
    """How a right number is scored when the written formula is not the expected form.

    ``award_value`` (default): once every expected value of a checkpoint is reached,
    that checkpoint keeps its full deterministic score. A formula that is neither
    equivalent nor listed does not take those points away. Formula-only checkpoints
    still need a matching formula. ``require_formula`` counts a checked formula as
    one more required part, so a different form lowers the score.
    """

    AWARD_VALUE = "award_value"
    REQUIRE_FORMULA = "require_formula"


class SubmissionStatus(StrEnum):
    PENDING = "pending"
    GRADING = "grading"
    GRADED = "graded"
    NEEDS_MANUAL_REVIEW = "needs_manual_review"
    FAILED = "failed"


class CheckpointType(StrEnum):
    NUMERIC = "numeric"
    FORMULA = "formula"
    ECONOMIC_LOGIC = "economic_logic"
    HYBRID = "hybrid"


class StepStatus(StrEnum):
    CORRECT = "correct"
    INCORRECT = "incorrect"
    PARTIAL = "partial"
    METHODOLOGICALLY_CORRECT = "methodologically_correct"
    SKIPPED = "skipped"
    NEEDS_MANUAL_REVIEW = "needs_manual_review"


class ErrorKind(StrEnum):
    """What the student should review. ``none`` when the step is fine."""

    NONE = "none"
    METHOD = "method"
    FORMULA = "formula"
    ARITHMETIC = "arithmetic"
    ECONOMIC_CONCLUSION = "economic_conclusion"


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExpectedValue(_Contract):
    """Numeric target already expressed in the canonical unit."""

    quantity: str = Field(min_length=1, description="Quantity name, e.g. MC, elasticity, profit.")
    value: float
    unit: str | None = None
    direction: str | None = Field(
        default=None,
        pattern="^(increase|decrease)$",
        description=(
            "For a change whose value is the positive magnitude: increase or decrease. "
            "Omit for a level such as price, quantity, or a signed after-minus-before "
            "difference that keeps its sign."
        ),
    )


class Checkpoint(_Contract):
    """One scoring step produced by the rubric builder and stored inside the rubric JSON."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    type: CheckpointType
    max_score: float = Field(ge=0)
    depends_on: list[str] = Field(default_factory=list)
    expected_values: list[ExpectedValue] = Field(default_factory=list)
    expected_formula: str | None = None
    alternative_formulas: list[str] = Field(
        default_factory=list,
        description=(
            "Other accepted methods for this checkpoint. A student expression "
            "equivalent to expected_formula or to any entry here is the right "
            "formula. Empty when there is no second method."
        ),
    )
    rubric_criteria: list[str] = Field(
        default_factory=list,
        description="What earns the logic points: argumentation, interpretation, curve direction.",
    )
    common_mistakes: list[str] = Field(default_factory=list)
    tolerance_abs: float | None = Field(
        default=None,
        ge=0,
        description="Overrides the task absolute tolerance for this checkpoint when set.",
    )
    tolerance_rel: float | None = Field(
        default=None,
        ge=0,
        description="Overrides the task relative tolerance for this checkpoint when set.",
    )
    deterministic_max_score: float | None = Field(default=None, ge=0)
    logic_max_score: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _split_matches_type(self) -> Self:
        if self.type in {CheckpointType.NUMERIC, CheckpointType.FORMULA}:
            if self.logic_max_score not in (None, 0):
                raise ValueError(f"{self.id}: logic_max_score is only for logic or hybrid")
        elif self.type is CheckpointType.ECONOMIC_LOGIC:
            if self.deterministic_max_score not in (None, 0):
                raise ValueError(f"{self.id}: economic_logic has no deterministic points")
        elif self.deterministic_max_score is None or self.logic_max_score is None:
            raise ValueError(f"{self.id}: hybrid checkpoints must set both score parts")
        elif abs(self.deterministic_max_score + self.logic_max_score - self.max_score) > 1e-6:
            raise ValueError(f"{self.id}: score parts must sum to max_score")
        return self


def deterministic_points(checkpoint: Checkpoint) -> float:
    """Points Stage 3A may award. Economic-logic checkpoints contribute 0."""

    if checkpoint.type is CheckpointType.ECONOMIC_LOGIC:
        return 0.0
    if checkpoint.type is CheckpointType.HYBRID:
        return float(checkpoint.deterministic_max_score or 0.0)
    return checkpoint.max_score


def logic_points(checkpoint: Checkpoint) -> float:
    """Points Stage 3B may award. Numeric and formula checkpoints contribute 0."""

    if checkpoint.type in {CheckpointType.NUMERIC, CheckpointType.FORMULA}:
        return 0.0
    if checkpoint.type is CheckpointType.HYBRID:
        return float(checkpoint.logic_max_score or 0.0)
    return checkpoint.max_score


class Rubric(_Contract):
    """Stage 1 output. Cached on the ``rubrics`` row for ``(task_id, task_version)``."""

    checkpoints: list[Checkpoint] = Field(min_length=1)
    entities: list[str] = Field(
        default_factory=list,
        description="Notation and quantities the normalizer should extract (P, Q, TC, MC, ...).",
    )
    max_score: float = Field(ge=0)

    @model_validator(mode="after")
    def _checkpoints_are_consistent(self) -> Self:
        ids = [checkpoint.id for checkpoint in self.checkpoints]
        if len(ids) != len(set(ids)):
            raise ValueError("checkpoint ids must be unique")
        seen: set[str] = set()
        for checkpoint in self.checkpoints:
            unknown = [dep for dep in checkpoint.depends_on if dep not in seen]
            if unknown:
                raise ValueError(
                    f"{checkpoint.id}: depends_on must name earlier checkpoints, unknown {unknown}"
                )
            if checkpoint.id in checkpoint.depends_on:
                raise ValueError(f"{checkpoint.id} depends on itself")
            seen.add(checkpoint.id)
        total = sum(checkpoint.max_score for checkpoint in self.checkpoints)
        if abs(total - self.max_score) > 1e-6:
            raise ValueError("sum of checkpoint max_score must equal rubric max_score")
        return self


class ExtractedNumber(_Contract):
    """A number taken from the student text and converted to the canonical unit."""

    checkpoint_id: str | None = None
    quantity: str = Field(min_length=1)
    raw_text: str = Field(description="Span as written by the student.")
    value: float = Field(description="Parsed number before unit normalization.")
    unit: str | None = None
    normalized_value: float = Field(description="Value in the rubric's canonical unit.")
    normalized_unit: str | None = None


class ExtractedFormula(_Contract):
    checkpoint_id: str | None = None
    expression: str = Field(min_length=1, description="Formula text for a later sympy check.")
    notation: dict[str, str] = Field(
        default_factory=dict,
        description="Symbol to meaning, e.g. MC -> предельные издержки.",
    )


class TextualClaim(_Contract):
    checkpoint_id: str | None = None
    claim: str
    quote: str = Field(description="Exact substring of the student submission, not a paraphrase.")


class NormalizedSubmission(_Contract):
    """Stage 2 output. The cache hash covers this document except ``content_hash``."""

    numbers: list[ExtractedNumber] = Field(default_factory=list)
    formulas: list[ExtractedFormula] = Field(default_factory=list)
    claims: list[TextualClaim] = Field(default_factory=list)
    content_hash: str | None = None


class CheckpointDeterministicResult(_Contract):
    checkpoint_id: str
    status: StepStatus
    score: float = Field(ge=0)
    max_score: float = Field(ge=0)
    cascade_from: list[str] = Field(
        default_factory=list,
        description="Earlier checkpoint ids whose errors were carried forward.",
    )
    method_correct: bool | None = None
    numeric_correct: bool | None = None
    formula_correct: bool | None = None
    detail: str = ""

    @model_validator(mode="after")
    def _score_within_max(self) -> Self:
        if self.score > self.max_score + 1e-6:
            raise ValueError(f"{self.checkpoint_id}: score cannot exceed max_score")
        return self


class DeterministicResult(_Contract):
    """Stage 3A output. One entry per checkpoint, in rubric order. No LLM."""

    checkpoints: list[CheckpointDeterministicResult]


class LogicPointGrade(_Contract):
    """One evidence-first logic score. A positive score requires a non-blank quote."""

    checkpoint_id: str
    score: float = Field(ge=0)
    max_score: float = Field(ge=0)
    quote: str = ""
    justification: str = ""
    status: StepStatus

    @model_validator(mode="after")
    def _quote_required_for_credit(self) -> Self:
        if self.score > self.max_score + 1e-6:
            raise ValueError(f"{self.checkpoint_id}: score cannot exceed max_score")
        if self.score > 0 and self.quote.strip() == "":
            raise ValueError(f"{self.checkpoint_id}: a positive logic score requires a quote")
        return self


class LogicGrade(_Contract):
    """Stage 3B output. Only economic_logic and hybrid checkpoints appear in ``points``."""

    points: list[LogicPointGrade]
    needs_manual_review: bool = False


class FeedbackItem(_Contract):
    checkpoint_id: str | None = None
    what_is_right: str = ""
    error_kind: ErrorKind = ErrorKind.NONE
    where: str = ""
    review_topic: str = ""


class CriterionBreakdown(_Contract):
    checkpoint_id: str
    title: str
    score: float = Field(ge=0)
    max_score: float = Field(ge=0)
    status: StepStatus
    cascade: bool = False

    @model_validator(mode="after")
    def _score_within_max(self) -> Self:
        if self.score > self.max_score + 1e-6:
            raise ValueError(f"{self.checkpoint_id}: score cannot exceed max_score")
        return self


class FinalReport(_Contract):
    """Stage 4 output. This document is what ``GradingResult.report`` stores."""

    breakdown: list[CriterionBreakdown]
    final_score: float = Field(ge=0)
    max_score: float = Field(ge=0)
    feedback: list[FeedbackItem]
    needs_manual_review: bool = False
    spoiler_included: bool = False

    @model_validator(mode="after")
    def _final_score_within_max(self) -> Self:
        if self.final_score > self.max_score + 1e-6:
            raise ValueError("final_score cannot exceed max_score")
        return self


class TaskGradingInput(_Contract):
    """ORM-free input to the pipeline. The API maps a ``Task`` row onto this.

    ``rubric`` is required before grading a submission. Build it when the task is
    saved, not once per submission.
    """

    task_id: UUID
    version: int = Field(ge=1)
    text: str
    reference_solution: str
    max_score: float = Field(ge=0)
    guidelines: str | None = None
    grading_mode: GradingMode = GradingMode.PRACTICE
    tolerance_abs: float | None = Field(default=0.01, ge=0)
    tolerance_rel: float | None = Field(default=0.01, ge=0)
    ecf_policy: ECFPolicy = ECFPolicy.FULL_SCORE
    score_decimals: int = Field(default=2, ge=0, le=6)
    rubric: Rubric | None = None
    rubric_revision: int = Field(
        default=1,
        ge=1,
        description="Draft of the rubric this grade is for. Part of the grading cache key.",
    )
