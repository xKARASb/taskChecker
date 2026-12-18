"""Submission and rubric HTTP API.

Stage unit tests monkeypatch the agents. ``test_end_to_end_grades_with_the_real_stages``
does not: rubric builder, normalizer, deterministic grader, logic grader, and
arbiter all run, with ``MockLLMProvider`` standing in for GigaChat.
"""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from app.db.base import Base
from app.db.session import get_db
from app.grading.normalizer import NormalizationFailed
from app.llm.factory import set_shared_llm_provider
from app.llm.mock import MockLLMProvider
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

_PASSWORD = "correct-horse"
_REFERENCE = "SECRET-REFERENCE-SOLUTION-99"
_QUOTE = "Кривая спроса сдвигается вправо."
_STUDENT = f"TC = 150 руб. {_QUOTE}"


@pytest.fixture
def api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'api.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr("app.db.session.get_sessionmaker", lambda: factory)

    def override_get_db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    set_shared_llm_provider(MockLLMProvider(default="{}"))
    with TestClient(app) as client:
        yield client, factory
    set_shared_llm_provider(None)
    app.dependency_overrides.clear()


def _register(client: TestClient) -> str:
    response = client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": _PASSWORD, "name": "Ада"},
    )
    assert response.status_code == 201, response.text
    return response.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _task_body() -> dict[str, object]:
    return {
        "title": "Спрос и издержки",
        "text": "Найдите TC и направление сдвига спроса.",
        "reference_solution": _REFERENCE,
        "max_score": 3,
        "guidelines": "SECRET-GUIDELINES",
        "grading_mode": "practice",
    }


def _rubric_json() -> str:
    return json.dumps(
        {
            "max_score": 3,
            "entities": ["TC"],
            "checkpoints": [
                {
                    "id": "tc",
                    "title": "Общие издержки",
                    "type": "numeric",
                    "max_score": 2,
                    "depends_on": [],
                    "expected_values": [{"quantity": "TC", "value": 150, "unit": "руб."}],
                },
                {
                    "id": "shift",
                    "title": "Сдвиг спроса",
                    "type": "economic_logic",
                    "max_score": 1,
                    "depends_on": [],
                    "rubric_criteria": ["указывает направление сдвига кривой спроса"],
                },
            ],
        },
        ensure_ascii=False,
    )


def _normalized_json() -> str:
    return json.dumps(
        {
            "numbers": [
                {
                    "checkpoint_id": "tc",
                    "quantity": "TC",
                    "raw_text": "150 руб.",
                    "value": 150,
                    "unit": "руб.",
                    "normalized_value": 150,
                    "normalized_unit": "руб.",
                }
            ],
            "formulas": [],
            "claims": [
                {
                    "checkpoint_id": "shift",
                    "claim": "спрос сдвигается вправо",
                    "quote": _QUOTE,
                }
            ],
        },
        ensure_ascii=False,
    )


def _logic_json() -> str:
    return json.dumps(
        {
            "needs_manual_review": False,
            "points": [
                {
                    "checkpoint_id": "shift",
                    "score": 1,
                    "max_score": 1,
                    "quote": _QUOTE,
                    "justification": "направление сдвига названо",
                    "status": "correct",
                }
            ],
        },
        ensure_ascii=False,
    )


def _feedback_json() -> str:
    return json.dumps(
        {
            "feedback": [
                {
                    "checkpoint_id": "tc",
                    "what_is_right": "Общие издержки найдены.",
                    "error_kind": "none",
                    "where": "",
                    "review_topic": "",
                },
                {
                    "checkpoint_id": "shift",
                    "what_is_right": "Направление сдвига указано.",
                    "error_kind": "none",
                    "where": "",
                    "review_topic": "",
                },
            ]
        },
        ensure_ascii=False,
    )


def _scripted() -> MockLLMProvider:
    return MockLLMProvider(
        script=[_rubric_json(), _normalized_json(), _logic_json(), _feedback_json()]
    )


def test_end_to_end_grades_with_the_real_stages(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    provider = _scripted()
    set_shared_llm_provider(provider)
    token = _register(client)
    created = client.post("/api/tasks", json=_task_body(), headers=_auth(token))
    assert created.status_code == 201, created.text
    task = created.json()
    rubric = client.get(f"/api/tasks/{task['id']}/rubric", headers=_auth(token))
    assert rubric.status_code == 200, rubric.text
    assert rubric.json()["status"] == "ready"
    assert rubric.json()["rubric"]["max_score"] == 3
    assert rubric.json()["error"] is None
    assert rubric.json()["approved"] is False
    assert rubric.json()["edited"] is False
    assert rubric.json()["rubric_revision"] == 1
    approved = client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved"] is True
    assert len(provider.calls) == 1
    assert provider.calls[0].model == "mock-strong"

    posted = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    assert posted.status_code == 202, posted.text
    body = posted.json()
    assert body["status"] == "queued"
    assert body["access_token"]

    polled = client.get(
        f"/public/submissions/{body['id']}",
        params={"access_token": body["access_token"]},
    )
    assert polled.status_code == 200, polled.text
    view = polled.json()
    assert view["status"] == "done"
    assert view["waiting_for_rubric"] is False
    assert view["score"] == 3
    assert view["max_score"] == 3
    assert view["feedback"]
    assert "Общие издержки найдены." in view["feedback"]
    assert [(item["title"], item["score"], item["status"]) for item in view["criteria"]] == [
        ("Общие издержки", 2.0, "correct"),
        ("Сдвиг спроса", 1.0, "correct"),
    ]
    assert _REFERENCE not in polled.text
    assert "SECRET-GUIDELINES" not in polled.text
    # Rubric build, normalize, logic, arbiter. Deterministic grading is Python.
    assert [call.model for call in provider.calls] == [
        "mock-strong",
        "mock-fast",
        "mock-strong",
        "mock-strong",
    ]

    calls_after_grade = len(provider.calls)
    again = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    assert again.status_code == 202
    repeated = client.get(
        f"/public/submissions/{again.json()['id']}",
        params={"access_token": again.json()["access_token"]},
    )
    assert repeated.json()["status"] == "done"
    assert repeated.json()["score"] == 3
    assert len(provider.calls) == calls_after_grade

    listed = client.get(f"/api/tasks/{task['id']}/submissions", headers=_auth(token))
    assert listed.status_code == 200
    assert len(listed.json()) == 2
    assert listed.json()[0]["student_name"] == "Петров"
    assert listed.json()[0]["status"] == "done"
    assert listed.json()[0]["score"] == 3

    detail = client.get(f"/api/submissions/{body['id']}", headers=_auth(token))
    assert detail.status_code == 200, detail.text
    full = detail.json()
    assert full["text"] == _STUDENT
    assert full["needs_manual_review"] is False
    assert full["report"]["final_score"] == 3
    assert full["report"]["spoiler_included"] is False
    assert full["report"]["breakdown"][0]["checkpoint_id"] == "tc"

    assert client.get(f"/public/submissions/{body['id']}").status_code == 422
    assert (
        client.get(
            f"/public/submissions/{body['id']}",
            params={"access_token": "not-the-token"},
        ).status_code
        == 404
    )
    other = client.post(
        "/api/auth/register",
        json={"email": "other@example.com", "password": _PASSWORD, "name": "Борис"},
    )
    assert client.get(
        f"/api/submissions/{body['id']}",
        headers=_auth(other.json()["access_token"]),
    ).status_code == 404


def test_failed_rubric_build_is_visible(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    set_shared_llm_provider(MockLLMProvider(default="{}"))
    token = _register(client)
    created = client.post("/api/tasks", json=_task_body(), headers=_auth(token))
    task_id = created.json()["id"]
    rubric = client.get(f"/api/tasks/{task_id}/rubric", headers=_auth(token))
    assert rubric.status_code == 200
    body = rubric.json()
    assert body["status"] == "needs_manual_review"
    assert body["rubric"] is None
    assert body["error"]
    assert body["task_version"] == 1


def test_rebuild_replaces_the_cached_rubric(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    provider = MockLLMProvider(script=[_rubric_json(), _rubric_json()])
    set_shared_llm_provider(provider)
    token = _register(client)
    created = client.post("/api/tasks", json=_task_body(), headers=_auth(token))
    task_id = created.json()["id"]
    rebuilt = client.post(f"/api/tasks/{task_id}/rubric/rebuild", headers=_auth(token))
    assert rebuilt.status_code == 202, rebuilt.text
    assert rebuilt.json()["status"] == "pending"
    ready = client.get(f"/api/tasks/{task_id}/rubric", headers=_auth(token))
    assert ready.json()["status"] == "ready"
    assert len(provider.calls) == 2


def test_grading_exceptions_do_not_fail_the_request(
    api: tuple[TestClient, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _factory = api
    set_shared_llm_provider(MockLLMProvider(script=[_rubric_json()]))
    token = _register(client)
    created = client.post("/api/tasks", json=_task_body(), headers=_auth(token))
    share = created.json()["share_token"]
    approved = client.post(
        f"/api/tasks/{created.json()['id']}/rubric/approve",
        headers=_auth(token),
    )
    assert approved.status_code == 200, approved.text

    async def explode(**kwargs: object) -> None:
        del kwargs
        raise RuntimeError("grader down")

    monkeypatch.setattr("app.api.grading_jobs.run_pipeline", explode)
    failed = client.post(
        f"/public/tasks/{share}/submissions",
        json={"student_name": "Петров", "text": "любой текст"},
    )
    assert failed.status_code == 202, failed.text
    failed_view = client.get(
        f"/public/submissions/{failed.json()['id']}",
        params={"access_token": failed.json()["access_token"]},
    )
    assert failed_view.json()["status"] == "failed"
    assert failed_view.json()["score"] is None
    teacher = client.get(
        f"/api/submissions/{failed.json()['id']}",
        headers=_auth(token),
    )
    assert teacher.json()["needs_manual_review"] is True

    async def review(**kwargs: object) -> None:
        del kwargs
        raise NormalizationFailed("unusable")

    monkeypatch.setattr("app.api.grading_jobs.run_pipeline", review)
    manual = client.post(
        f"/public/tasks/{share}/submissions",
        json={"student_name": "Петров", "text": "другой текст"},
    )
    assert manual.status_code == 202
    manual_view = client.get(
        f"/public/submissions/{manual.json()['id']}",
        params={"access_token": manual.json()["access_token"]},
    )
    assert manual_view.json()["status"] == "needs_manual_review"
    assert manual_view.json()["criteria"] is None


def test_student_feedback_names_the_error_in_russian() -> None:
    from app.api.submissions import _feedback_text
    from app.grading.contracts import (
        CriterionBreakdown,
        ErrorKind,
        FeedbackItem,
        FinalReport,
        StepStatus,
    )

    report = FinalReport(
        breakdown=[
            CriterionBreakdown(
                checkpoint_id="mc",
                title="MC",
                score=0,
                max_score=1,
                status=StepStatus.INCORRECT,
            )
        ],
        final_score=0,
        max_score=1,
        feedback=[
            FeedbackItem(
                checkpoint_id="mc",
                what_is_right="Число найдено.",
                error_kind=ErrorKind.FORMULA,
                where="Формула MC неверна.",
                review_topic="Производная издержек.",
            )
        ],
    )
    text = _feedback_text(report)
    assert text == (
        "Число найдено. Ошибка: формула. Формула MC неверна. Производная издержек."
    )
    assert "formula" not in text


def test_unknown_share_and_blank_submission_are_rejected(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    missing = client.post(
        "/public/tasks/missing/submissions",
        json={"student_name": "Петров", "text": "ответ"},
    )
    assert missing.status_code == 404
    set_shared_llm_provider(MockLLMProvider(script=[_rubric_json()]))
    token = _register(client)
    created = client.post("/api/tasks", json=_task_body(), headers=_auth(token))
    share = created.json()["share_token"]
    blank = client.post(
        f"/public/tasks/{share}/submissions",
        json={"student_name": "  ", "text": "ответ"},
    )
    assert blank.status_code == 422
