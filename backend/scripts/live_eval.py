"""Opt-in live grading of the economics fixtures against GigaChat.

Run from anywhere:

    python backend/scripts/live_eval.py

The script exits 0 without calling the network when ``GIGACHAT_CREDENTIALS``
is empty. CI leaves that variable empty, so this file is not part of pytest.

When the key is set, each fixture submission is graded with ``run_pipeline``
on the hand-written rubric (the cached rubric, not a new rubric build). A
table prints the expected final-score range next to the actual score. The
credential is never printed.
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
from app.grading.normalizer import NormalizationFailed  # noqa: E402
from app.grading.pipeline import run_pipeline  # noqa: E402
from app.llm import ModelRole, create_llm_provider  # noqa: E402

FIXTURES = BACKEND / "tests" / "fixtures" / "economics"


def _cases() -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(FIXTURES.glob("*.json"))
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
    try:
        for case in cases:
            prepared = _task(case)
            for submission in case["submissions"]:
                label = f"{case['id']}/{submission['id']}"
                span = submission["expected_final_score"]
                expected = f"{span['min']:g}–{span['max']:g}"
                try:
                    result = await run_pipeline(
                        provider=provider,
                        task=prepared,
                        submission_text=submission["text"],
                        cache=None,
                    )
                except (NormalizationFailed, Exception) as exc:  # noqa: BLE001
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

    print(f"\n{passed}/{total} inside the expected range.")
    if failed:
        print("Outside the range:")
        for item in failed:
            print(f"  - {item}")
    return 0


def main() -> None:
    sys.exit(asyncio.run(_run()))


if __name__ == "__main__":
    main()
