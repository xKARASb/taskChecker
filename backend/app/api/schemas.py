"""Request and response bodies for teacher auth and tasks."""

import math
import re
from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.grading.contracts import ECFPolicy, GradingMode, Rubric, StepStatus

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_UPDATE_REQUIRED = (
    "title",
    "text",
    "reference_solution",
    "max_score",
    "grading_mode",
    "ecf_policy",
    "score_decimals",
)


def _email(value: str) -> str:
    email = value.strip().lower()
    if len(email) > 320 or _EMAIL.fullmatch(email) is None:
        raise ValueError("invalid email")
    return email


def _password(value: str) -> str:
    if not 8 <= len(value) <= 128:
        raise ValueError("password must be 8 to 128 characters")
    return value


def _required_text(value: str, max_length: int | None = None) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("must not be empty")
    if max_length is not None and len(cleaned) > max_length:
        raise ValueError(f"must be at most {max_length} characters")
    return cleaned


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


def _positive_score(value: float | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("max_score must be a positive finite number")
    if not math.isfinite(value) or value <= 0:
        raise ValueError("max_score must be a positive finite number")
    return float(value)


def _tolerance(value: float | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("tolerance must be a non-negative finite number or null")
    if not math.isfinite(value) or value < 0:
        raise ValueError("tolerance must be a non-negative finite number or null")
    return float(value)


def _decimals(value: int | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 6:
        raise ValueError("score_decimals must be an integer from 0 to 6")
    return value


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str
    name: str

    @field_validator("email")
    @classmethod
    def email_ok(cls, value: str) -> str:
        return _email(value)

    @field_validator("password")
    @classmethod
    def password_ok(cls, value: str) -> str:
        return _password(value)

    @field_validator("name")
    @classmethod
    def name_ok(cls, value: str) -> str:
        return _required_text(value, 200)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str

    @field_validator("email")
    @classmethod
    def email_ok(cls, value: str) -> str:
        return _email(value)

    @field_validator("password")
    @classmethod
    def password_ok(cls, value: str) -> str:
        return _password(value)


class TeacherOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    name: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    teacher: TeacherOut


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    text: str
    reference_solution: str
    max_score: float
    guidelines: str | None = None
    grading_mode: GradingMode = GradingMode.PRACTICE
    tolerance_abs: float | None = 0.01
    tolerance_rel: float | None = 0.01
    ecf_policy: ECFPolicy = ECFPolicy.FULL_SCORE
    score_decimals: int = 2

    @field_validator("title")
    @classmethod
    def title_ok(cls, value: str) -> str:
        return _required_text(value, 300)

    @field_validator("text", "reference_solution")
    @classmethod
    def body_ok(cls, value: str) -> str:
        return _required_text(value)

    @field_validator("guidelines")
    @classmethod
    def guidelines_ok(cls, value: str | None) -> str | None:
        return _optional_text(value)

    @field_validator("max_score")
    @classmethod
    def score_ok(cls, value: float) -> float:
        checked = _positive_score(value)
        if checked is None:
            raise ValueError("max_score must be a positive finite number")
        return checked

    @field_validator("tolerance_abs", "tolerance_rel")
    @classmethod
    def tolerance_ok(cls, value: float | None) -> float | None:
        return _tolerance(value)

    @field_validator("score_decimals")
    @classmethod
    def decimals_ok(cls, value: int) -> int:
        checked = _decimals(value)
        if checked is None:
            raise ValueError("score_decimals must be an integer from 0 to 6")
        return checked


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    text: str | None = None
    reference_solution: str | None = None
    max_score: float | None = None
    guidelines: str | None = None
    grading_mode: GradingMode | None = None
    tolerance_abs: float | None = None
    tolerance_rel: float | None = None
    ecf_policy: ECFPolicy | None = None
    score_decimals: int | None = None

    @field_validator("title")
    @classmethod
    def title_ok(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _required_text(value, 300)

    @field_validator("text", "reference_solution")
    @classmethod
    def body_ok(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _required_text(value)

    @field_validator("guidelines")
    @classmethod
    def guidelines_ok(cls, value: str | None) -> str | None:
        return _optional_text(value)

    @field_validator("max_score")
    @classmethod
    def score_ok(cls, value: float | None) -> float | None:
        return _positive_score(value)

    @field_validator("tolerance_abs", "tolerance_rel")
    @classmethod
    def tolerance_ok(cls, value: float | None) -> float | None:
        return _tolerance(value)

    @field_validator("score_decimals")
    @classmethod
    def decimals_ok(cls, value: int | None) -> int | None:
        return _decimals(value)

    @model_validator(mode="after")
    def reject_null_required(self) -> Self:
        for name in _UPDATE_REQUIRED:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class TaskOut(BaseModel):
    """Teacher view. Includes the reference solution. Never includes a rubric."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    text: str
    reference_solution: str
    max_score: float
    guidelines: str | None
    version: int
    share_token: str
    grading_mode: GradingMode
    tolerance_abs: float | None
    tolerance_rel: float | None
    ecf_policy: ECFPolicy
    score_decimals: int
    created_at: datetime
    updated_at: datetime


class PublicTaskOut(BaseModel):
    """Student view. Reference solution, guidelines, and rubric are absent."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    text: str
    max_score: float
    grading_mode: GradingMode
    share_token: str


class SubmissionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_name: str
    text: str

    @field_validator("student_name")
    @classmethod
    def name_ok(cls, value: str) -> str:
        return _required_text(value, 200)

    @field_validator("text")
    @classmethod
    def text_ok(cls, value: str) -> str:
        return _required_text(value)


class SubmissionQueued(BaseModel):
    id: UUID
    access_token: str
    status: str = "queued"


class CriterionOut(BaseModel):
    title: str
    score: float
    max_score: float
    status: StepStatus


class StudentSubmissionOut(BaseModel):
    """Student poll. No reference solution and no expected values."""

    id: UUID
    status: str
    score: float | None
    max_score: float
    feedback: str | None
    criteria: list[CriterionOut] | None
    waiting_for_rubric: bool = False


class TeacherSubmissionListItem(BaseModel):
    id: UUID
    student_name: str
    created_at: datetime
    status: str
    score: float | None
    max_score: float
    waiting_for_rubric: bool = False


class RegradeAccepted(BaseModel):
    id: UUID
    status: str = "queued"


class TeacherSubmissionOut(BaseModel):
    id: UUID
    student_name: str
    text: str
    status: str
    created_at: datetime
    score: float | None
    max_score: float
    report: dict | None
    feedback: str | None
    needs_manual_review: bool


class RubricStatusOut(BaseModel):
    task_version: int
    status: str
    rubric: Rubric | None
    error: str | None
    approved: bool
    approved_at: datetime | None
    edited: bool
    rubric_revision: int


class RubricIssueOut(BaseModel):
    path: str
    message: str
