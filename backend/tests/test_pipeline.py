"""Pipeline wiring. Stages are monkeypatched so these tests ignore their internals."""

from uuid import uuid4

import pytest
from app.grading.contracts import (
    Checkpoint,
    CheckpointDeterministicResult,
    CheckpointType,
    CriterionBreakdown,
    DeterministicResult,
    ErrorKind,
    ExpectedValue,
    FeedbackItem,
    FinalReport,
    LogicGrade,
    LogicPointGrade,
    NormalizedSubmission,
    Rubric,
    StepStatus,
    TaskGradingInput,
)
from app.grading.normalizer import NormalizationFailed
from app.grading.pipeline import run_pipeline
from app.llm.mock import MockLLMProvider


def _rubric() -> Rubric:
    return Rubric(
        max_score=2,
        entities=["TC"],
        checkpoints=[
            Checkpoint(
                id="tc",
                title="Общие издержки",
                type=CheckpointType.NUMERIC,
                max_score=1,
                expected_values=[ExpectedValue(quantity="TC", value=150, unit="руб.")],
            ),
            Checkpoint(
                id="shift",
                title="Сдвиг спроса",
                type=CheckpointType.ECONOMIC_LOGIC,
                max_score=1,
                rubric_criteria=["направление сдвига"],
            ),
        ],
    )


def _task(**overrides: object) -> TaskGradingInput:
    body: dict[str, object] = {
        "task_id": uuid4(),
        "version": 1,
        "text": "условие",
        "reference_solution": "эталон",
        "max_score": 2,
        "rubric": _rubric(),
    }
    body.update(overrides)
    return TaskGradingInput.model_validate(body)


def _normalized() -> NormalizedSubmission:
    return NormalizedSubmission()


def _report(*, manual: bool = False, score: float = 1, note: str = "Верно.") -> FinalReport:
    return FinalReport(
        breakdown=[
            CriterionBreakdown(
                checkpoint_id="tc",
                title="Общие издержки",
                score=score,
                max_score=1,
                status=StepStatus.CORRECT,
            ),
            CriterionBreakdown(
                checkpoint_id="shift",
                title="Сдвиг спроса",
                score=0,
                max_score=1,
                status=StepStatus.INCORRECT,
            ),
        ],
        final_score=score,
        max_score=2,
        feedback=[
            FeedbackItem(
                checkpoint_id="tc",
                what_is_right=note,
                error_kind=ErrorKind.NONE,
            )
        ],
        needs_manual_review=manual,
    )


class _Cache:
    def __init__(self, stored: FinalReport | None = None) -> None:
        self.stored = stored
        self.gets = 0
        self.puts: list[FinalReport] = []
        self.revisions: list[int] = []

    def get(
        self,
        *,
        task_id: object,
        task_version: int,
        rubric_revision: int,
        normalized_hash: str,
    ) -> FinalReport | None:
        del task_id, task_version, normalized_hash
        self.gets += 1
        self.revisions.append(rubric_revision)
        return self.stored

    def put(
        self,
        *,
        task_id: object,
        task_version: int,
        rubric_revision: int,
        normalized_hash: str,
        report: FinalReport,
    ) -> None:
        del task_id, task_version, normalized_hash
        self.revisions.append(rubric_revision)
        self.puts.append(report)
        if self.stored is None:
            self.stored = report


def _install(
    monkeypatch: pytest.MonkeyPatch,
    *,
    manual_logic: bool = False,
    forget_flag: bool = False,
) -> dict[str, int]:
    calls = {"normalize": 0, "deterministic": 0, "logic": 0, "arbitrate": 0}

    async def normalize(**kwargs: object) -> NormalizedSubmission:
        del kwargs
        calls["normalize"] += 1
        return _normalized()

    def deterministic(**kwargs: object) -> DeterministicResult:
        del kwargs
        calls["deterministic"] += 1
        return DeterministicResult(
            checkpoints=[
                CheckpointDeterministicResult(
                    checkpoint_id="tc",
                    status=StepStatus.NEEDS_MANUAL_REVIEW if manual_logic else StepStatus.CORRECT,
                    score=0 if manual_logic else 1,
                    max_score=1,
                ),
                CheckpointDeterministicResult(
                    checkpoint_id="shift",
                    status=StepStatus.SKIPPED,
                    score=0,
                    max_score=0,
                ),
            ]
        )

    async def logic(**kwargs: object) -> LogicGrade:
        del kwargs
        calls["logic"] += 1
        return LogicGrade(
            points=[
                LogicPointGrade(
                    checkpoint_id="shift",
                    score=0,
                    max_score=1,
                    status=StepStatus.INCORRECT,
                )
            ],
            needs_manual_review=manual_logic,
        )

    async def arbitrate(**kwargs: object) -> FinalReport:
        del kwargs
        calls["arbitrate"] += 1
        return _report(manual=False if forget_flag else manual_logic)

    monkeypatch.setattr("app.grading.pipeline.normalize_submission", normalize)
    monkeypatch.setattr("app.grading.pipeline.grade_deterministic", deterministic)
    monkeypatch.setattr("app.grading.pipeline.grade_logic", logic)
    monkeypatch.setattr("app.grading.pipeline.arbitrate", arbitrate)
    return calls


@pytest.mark.asyncio
async def test_missing_rubric_raises() -> None:
    with pytest.raises(ValueError, match="rubric"):
        await run_pipeline(
            provider=MockLLMProvider(),
            task=_task(rubric=None),
            submission_text="ответ",
        )


@pytest.mark.asyncio
async def test_cache_hit_skips_grading_stages(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _install(monkeypatch)
    cached = _report(note="из кэша")
    cache = _Cache(stored=cached)
    provider = MockLLMProvider()

    first = await run_pipeline(
        provider=provider,
        task=_task(),
        submission_text="ответ",
        cache=cache,
    )

    assert first.report.feedback[0].what_is_right == "из кэша"
    assert len(first.normalized_hash) == 64
    assert calls == {"normalize": 1, "deterministic": 0, "logic": 0, "arbitrate": 0}
    assert provider.calls == []
    assert cache.puts == []


@pytest.mark.asyncio
async def test_cache_miss_runs_stages_and_stores_the_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install(monkeypatch)
    cache = _Cache()

    result = await run_pipeline(
        provider=MockLLMProvider(),
        task=_task(),
        submission_text="ответ",
        cache=cache,
    )

    assert calls == {"normalize": 1, "deterministic": 1, "logic": 1, "arbitrate": 1}
    assert cache.puts == [result.report]
    assert result.report.final_score == 1
    assert cache.revisions == [1, 1, 1]


@pytest.mark.asyncio
async def test_same_hash_on_the_same_task_skips_later_stages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install(monkeypatch)
    cache = _Cache()
    task = _task()

    await run_pipeline(provider=MockLLMProvider(), task=task, submission_text="один", cache=cache)
    await run_pipeline(provider=MockLLMProvider(), task=task, submission_text="два", cache=cache)

    assert calls["normalize"] == 2
    assert calls["deterministic"] == 1
    assert calls["logic"] == 1
    assert calls["arbitrate"] == 1


@pytest.mark.asyncio
async def test_manual_review_is_kept_when_the_arbiter_drops_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install(monkeypatch, manual_logic=True, forget_flag=True)

    result = await run_pipeline(
        provider=MockLLMProvider(),
        task=_task(),
        submission_text="ответ",
    )

    assert result.report.needs_manual_review is True


@pytest.mark.asyncio
async def test_normalization_failure_is_not_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    async def normalize(**kwargs: object) -> NormalizedSubmission:
        del kwargs
        raise NormalizationFailed("schema")

    monkeypatch.setattr("app.grading.pipeline.normalize_submission", normalize)
    cache = _Cache()

    with pytest.raises(NormalizationFailed):
        await run_pipeline(
            provider=MockLLMProvider(),
            task=_task(),
            submission_text="ответ",
            cache=cache,
        )

    assert cache.puts == []


@pytest.mark.asyncio
async def test_duplicate_cache_put_keeps_the_stored_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install(monkeypatch)
    original = _report(note="уже сохранено")
    cache = _Cache(stored=original)
    # A hit would skip grading. Clear the visible row after get so the miss
    # path runs, then put restores the original row the way a duplicate key does.
    seen = {"get": 0}

    def get(
        *,
        task_id: object,
        task_version: int,
        rubric_revision: int,
        normalized_hash: str,
    ) -> FinalReport | None:
        del task_id, task_version, rubric_revision, normalized_hash
        seen["get"] += 1
        if seen["get"] == 1:
            return None
        return original

    def put(
        *,
        task_id: object,
        task_version: int,
        rubric_revision: int,
        normalized_hash: str,
        report: FinalReport,
    ) -> None:
        del task_id, task_version, rubric_revision, normalized_hash, report
        cache.puts.append(original)

    cache.get = get  # type: ignore[method-assign]
    cache.put = put  # type: ignore[method-assign]

    result = await run_pipeline(
        provider=MockLLMProvider(),
        task=_task(),
        submission_text="ответ",
        cache=cache,
    )

    assert result.report.feedback[0].what_is_right == "уже сохранено"
    assert len(cache.puts) == 1
