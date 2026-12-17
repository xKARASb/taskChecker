"""Opt-in live grading of the economics fixtures against GigaChat.

Run from anywhere:

    python backend/scripts/live_eval.py

The script exits 0 without calling the network when ``GIGACHAT_CREDENTIALS``
is empty. CI leaves that variable empty, so this file is not part of pytest.

When the key is set, each fixture submission is graded with ``run_pipeline``
on the hand-written rubric (the cached rubric, not a new rubric build), one
submission at a time. A 429 is retried with backoff. A case that is still
rate-limited after those retries is listed separately and is not a score
failure. A table prints the expected final-score range next to the actual
score. The credential is never printed.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

from app.config import get_settings  # noqa: E402
from app.grading.contracts import (  # noqa: E402
    ECFPolicy,
    GradingMode,
    Rubric,
    TaskGradingInput,
)
from app.grading.pipeline import run_pipeline  # noqa: E402
from app.llm import LLMRateLimitError, ModelRole, create_llm_provider  # noqa: E402

FIXTURES = BACKEND / "tests" / "fixtures" / "economics"
_RATE_LIMIT_ATTEMPTS = 5
_BACKOFF_SECONDS = 5.0
_BACKOFF_CAP_SECONDS = 90.0


def _cases() -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8")) for path in sorted(FIXTURES.glob("*.json"))
    ]


def _redact(message: str, secret: str) -> str:
    text = " ".join(message.split())
    if secret:
        text = text.replace(secret, "[redacted]")
    for marker in ("Basic ", "Bearer "):
        start = text.find(marker)
        if start == -1:
            continue
        end = start + len(marker)
        while end < len(text) and not text[end].isspace():
            end += 1
        text = text[:start] + marker + "[redacted]" + text[end:]
    return text[:240]


def _task(case: dict) -> TaskGradingInput:
    return TaskGradingInput(
        task_id=uuid4(),
        version=1,
        text=case["text"],
        reference_solution=case["reference_solution"],
        max_score=case["max_score"],
        guidelines=case.get("guidelines"),
        grading_mode=GradingMode(case["grading_mode"]),
        tolerance_abs=case["tolerance_abs"],
        tolerance_rel=case["tolerance_rel"],
        ecf_policy=ECFPolicy(case["ecf_policy"]),
        score_decimals=case["score_decimals"],
        rubric=Rubric.model_validate(case["rubric"]),
    )


def _digest(report) -> str:
    parts = [f"{row.checkpoint_id}={row.status.value}:{row.score:g}" for row in report.breakdown]
    return " ".join(parts)


def _rate_limit_wait(exc: LLMRateLimitError, fallback: float) -> float:
    hinted = exc.retry_after_seconds
    if hinted is not None and hinted > 0:
        return min(float(hinted), _BACKOFF_CAP_SECONDS)
    return min(max(fallback, 1.0), _BACKOFF_CAP_SECONDS)


async def _grade(provider, task, submission_text: str, label: str):
    """Grade one submission. Retry only when the provider is rate-limited."""

    delay = _BACKOFF_SECONDS
    last_error: LLMRateLimitError | None = None
    for attempt in range(_RATE_LIMIT_ATTEMPTS):
        try:
            return await run_pipeline(
                provider=provider,
                task=task,
                submission_text=submission_text,
                cache=None,
            )
        except LLMRateLimitError as exc:
            last_error = exc
            if attempt + 1 >= _RATE_LIMIT_ATTEMPTS:
                break
            wait = _rate_limit_wait(exc, delay)
            print(
                f"      {label}: rate limited, retry {attempt + 2}/{_RATE_LIMIT_ATTEMPTS} "
                f"in {wait:.0f}s",
                flush=True,
            )
            await asyncio.sleep(wait)
            delay = min(delay * 2, _BACKOFF_CAP_SECONDS)
    assert last_error is not None
    raise last_error


async def _run() -> int:
    settings = get_settings()
    secret = settings.gigachat_credentials.strip()
    if not secret:
        print("GIGACHAT_CREDENTIALS is not set; skipping live eval.")
        return 0

    cases = _cases()
    total = sum(len(case["submissions"]) for case in cases)
    print(
        f"Live eval: {total} submissions via run_pipeline, "
        f"fast={settings.model_name(ModelRole.FAST)}, "
        f"strong={settings.model_name(ModelRole.STRONG)}"
    )
    provider = create_llm_provider(settings)
    passed = 0
    failed: list[str] = []
    limited: list[str] = []
    try:
        for case in cases:
            prepared = _task(case)
            for index, submission in enumerate(case["submissions"]):
                if index or case is not cases[0]:
                    await asyncio.sleep(1.0)
                label = f"{case['id']}/{submission['id']}"
                span = submission["expected_final_score"]
                expected = f"{span['min']:g}–{span['max']:g}"
                try:
                    result = await _grade(provider, prepared, submission["text"], label)
                except LLMRateLimitError as exc:
                    detail = _redact(f"{type(exc).__name__}: {exc}", secret)
                    print(f"RATE  {label:42} expected {expected:12} {detail}", flush=True)
                    limited.append(f"{label} [{submission['kind']}] {detail}")
                    continue
                except Exception as exc:  # noqa: BLE001
                    detail = _redact(f"{type(exc).__name__}: {exc}", secret)
                    print(f"FAIL  {label:42} expected {expected:12} {detail}", flush=True)
                    failed.append(f"{label} [{submission['kind']}] {detail}")
                    continue
                actual = result.report.final_score
                ok = span["min"] - 1e-9 <= actual <= span["max"] + 1e-9
                mark = "ok   " if ok else "FAIL "
                review = " review" if result.report.needs_manual_review else ""
                print(
                    f"{mark} {label:42} expected {expected:12} actual {actual:g}{review}",
                    flush=True,
                )
                print(f"      {_digest(result.report)}", flush=True)
                if ok:
                    passed += 1
                else:
                    failed.append(
                        f"{label} [{submission['kind']}] actual {actual:g} "
                        f"not in {expected}{review}"
                    )
    finally:
        client = getattr(provider, "_client", None)
        if client is not None:
            await client.aclose()

    scored = total - len(limited)
    print(f"\n{passed}/{scored} inside the expected range.")
    if limited:
        print(f"{len(limited)} rate-limited and not scored:")
        for item in limited:
            print(f"  - {item}")
    if failed:
        print("Outside the range:")
        for item in failed:
            print(f"  - {item}")
    return 0


def main() -> None:
    sys.exit(asyncio.run(_run()))


if __name__ == "__main__":
    main()
