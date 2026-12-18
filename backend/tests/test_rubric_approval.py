"""Teacher rubric approval: edit, approve, queue, regrade, and cache revision."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from app.db.base import Base
from app.db.models import GradingResult, RubricJob, RubricJobStatus
from app.db.session import get_db
from app.llm.factory import set_shared_llm_provider
from app.llm.mock import MockLLMProvider
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from tests.test_grading_api import (
    _REFERENCE,
    _STUDENT,
    _auth,
    _feedback_json,
    _logic_json,
    _normalized_json,
    _register,
    _rubric_json,
    _task_body,
)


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


def _grade_script() -> list[str]:
    return [_normalized_json(), _logic_json(), _feedback_json()]


def _valid_rubric(**overrides: object) -> dict[str, object]:
    rubric = json.loads(_rubric_json())
    rubric.update(overrides)
    return rubric


def _create(
    client: TestClient, token: str, provider: MockLLMProvider | None = None
) -> dict[str, object]:
    if provider is not None:
        set_shared_llm_provider(provider)
    created = client.post("/api/tasks", json=_task_body(), headers=_auth(token))
    assert created.status_code == 201, created.text
    return created.json()


def _errors(response: object) -> list[dict[str, str]]:
    body = response.json()  # type: ignore[attr-defined]
    assert response.status_code == 422  # type: ignore[attr-defined]
    assert set(body) == {"errors"}
    assert body["errors"]
    assert all(set(item) == {"path", "message"} for item in body["errors"])
    return body["errors"]


def test_submissions_stay_queued_until_approval_then_all_are_graded(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    provider = MockLLMProvider(script=[_rubric_json(), *_grade_script(), *_grade_script()])
    token = _register(client)
    task = _create(client, token, provider)
    calls_after_build = len(provider.calls)

    first = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    second = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Сидорова", "text": "Другой ответ про спрос."},
    )
    assert first.status_code == 202
    assert second.status_code == 202
    assert len(provider.calls) == calls_after_build

    polled = client.get(
        f"/public/submissions/{first.json()['id']}",
        params={"access_token": first.json()["access_token"]},
    )
    assert polled.json()["status"] == "queued"
    assert polled.json()["waiting_for_rubric"] is True
    assert polled.json()["score"] is None
    assert _REFERENCE not in polled.text

    listed = client.get(f"/api/tasks/{task['id']}/submissions", headers=_auth(token))
    assert listed.status_code == 200
    assert [item["status"] for item in listed.json()] == ["queued", "queued"]
    assert all(item["waiting_for_rubric"] is True for item in listed.json())

    approved = client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved"] is True
    assert approved.json()["approved_at"]
    assert approved.json()["edited"] is False
    again = client.get(
        f"/public/submissions/{first.json()['id']}",
        params={"access_token": first.json()["access_token"]},
    )
    other = client.get(
        f"/public/submissions/{second.json()['id']}",
        params={"access_token": second.json()["access_token"]},
    )
    assert again.json()["status"] == "done"
    assert again.json()["waiting_for_rubric"] is False
    assert other.json()["status"] == "done"
    assert len(provider.calls) == calls_after_build + 6


def test_put_uses_post_validation_and_does_not_call_the_model(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    provider = MockLLMProvider(script=[_rubric_json()])
    token = _register(client)
    task = _create(client, token, provider)
    calls = len(provider.calls)
    current = client.get(f"/api/tasks/{task['id']}/rubric", headers=_auth(token)).json()
    edited = current["rubric"]
    edited["checkpoints"][0]["title"] = "Изменено учителем"

    saved = client.put(
        f"/api/tasks/{task['id']}/rubric",
        json={"rubric": edited},
        headers=_auth(token),
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["approved"] is False
    assert body["approved_at"] is None
    assert body["edited"] is True
    assert body["rubric_revision"] == current["rubric_revision"] + 1
    assert body["status"] == "ready"
    assert body["rubric"]["checkpoints"][0]["title"] == "Изменено учителем"
    assert len(provider.calls) == calls

    unchanged = current["rubric_revision"]
    # The failed edit above already incremented. Capture the stored revision.
    stored_revision = body["rubric_revision"]
    duplicate = _valid_rubric()
    duplicate["checkpoints"].append(dict(duplicate["checkpoints"][0]))
    errors = _errors(
        client.put(
            f"/api/tasks/{task['id']}/rubric",
            json={"rubric": duplicate},
            headers=_auth(token),
        )
    )
    assert any("unique" in item["message"] for item in errors)
    assert client.get(f"/api/tasks/{task['id']}/rubric", headers=_auth(token)).json()[
        "rubric_revision"
    ] == stored_revision
    assert len(provider.calls) == calls
    assert unchanged == current["rubric_revision"]


def test_put_rejects_each_post_validation_rule(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    provider = MockLLMProvider(script=[_rubric_json()])
    token = _register(client)
    task = _create(client, token, provider)
    url = f"/api/tasks/{task['id']}/rubric"
    headers = _auth(token)

    def put(rubric: dict[str, object]) -> list[dict[str, str]]:
        return _errors(client.put(url, json={"rubric": rubric}, headers=headers))

    forward = _valid_rubric()
    forward["checkpoints"][0]["depends_on"] = ["shift"]
    assert any("earlier" in item["message"] for item in put(forward))

    looped = _valid_rubric()
    looped["checkpoints"][0]["depends_on"] = ["tc"]
    assert any("depends on itself" in item["message"] for item in put(looped))

    scores = _valid_rubric()
    scores["max_score"] = 4
    scores["checkpoints"][0]["max_score"] = 3
    messages = put(scores)
    assert any(
        item["path"] == "max_score" and "task max_score" in item["message"] for item in messages
    )

    typed = _valid_rubric()
    typed["checkpoints"][0]["type"] = "essay"
    typed_errors = put(typed)
    assert any(item["path"] == "checkpoints[0].type" for item in typed_errors)

    formula = _valid_rubric()
    formula["checkpoints"][0]["expected_formula"] = "Eq(MC, Derivative(TC, Q))"
    formula_errors = put(formula)
    assert any(
        item["path"] == "checkpoints[0].expected_formula" and "sympy" in item["message"]
        for item in formula_errors
    )

    quantities = _valid_rubric()
    quantities["checkpoints"][1]["expected_values"] = [
        {"quantity": "TC", "value": 10, "unit": "руб."}
    ]
    quantity_errors = put(quantities)
    assert any("not distinct" in item["message"] for item in quantity_errors)
    assert any(item["path"].endswith(".quantity") for item in quantity_errors)

    missing = client.put(url, json={}, headers=headers)
    assert any(item["path"] == "rubric" for item in _errors(missing))
    assert len(provider.calls) == 1


def test_approve_rejects_a_rubric_that_is_not_ready(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, factory = api
    set_shared_llm_provider(MockLLMProvider(default="{}"))
    token = _register(client)
    task = _create(client, token)
    manual = client.get(f"/api/tasks/{task['id']}/rubric", headers=_auth(token))
    assert manual.json()["status"] == "needs_manual_review"
    assert manual.json()["rubric"] is None
    assert manual.json()["approved"] is False
    denied = client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    assert denied.status_code == 409

    with factory() as session:
        job = session.scalar(select(RubricJob))
        assert job is not None
        job.status = RubricJobStatus.FAILED
        session.commit()
    failed = client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    assert failed.status_code == 409

    with factory() as session:
        job = session.scalar(select(RubricJob))
        assert job is not None
        job.status = RubricJobStatus.PENDING
        session.commit()
    pending = client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    assert pending.status_code == 409


def test_needs_manual_review_with_a_rubric_can_be_approved(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, factory = api
    provider = MockLLMProvider(script=[_rubric_json(), *_grade_script()])
    token = _register(client)
    task = _create(client, token, provider)
    with factory() as session:
        job = session.scalar(select(RubricJob))
        assert job is not None
        job.status = RubricJobStatus.NEEDS_MANUAL_REVIEW
        job.error = "teacher should look"
        session.commit()
    viewed = client.get(f"/api/tasks/{task['id']}/rubric", headers=_auth(token))
    assert viewed.json()["status"] == "needs_manual_review"
    assert viewed.json()["rubric"]["max_score"] == 3
    posted = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    approved = client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved"] is True
    polled = client.get(
        f"/public/submissions/{posted.json()['id']}",
        params={"access_token": posted.json()["access_token"]},
    )
    assert polled.json()["status"] == "done"


def test_rebuild_and_version_bump_reset_approval(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    provider = MockLLMProvider(
        script=[
            _rubric_json(),
            *_grade_script(),
            _rubric_json(),
            *_grade_script(),
            _rubric_json(),
        ]
    )
    token = _register(client)
    task = _create(client, token, provider)
    approved = client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    assert approved.json()["approved"] is True
    graded = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    assert (
        client.get(
            f"/public/submissions/{graded.json()['id']}",
            params={"access_token": graded.json()["access_token"]},
        ).json()["status"]
        == "done"
    )

    rebuilt = client.post(f"/api/tasks/{task['id']}/rubric/rebuild", headers=_auth(token))
    assert rebuilt.status_code == 202
    assert rebuilt.json()["status"] == "pending"
    ready = client.get(f"/api/tasks/{task['id']}/rubric", headers=_auth(token)).json()
    assert ready["status"] == "ready"
    assert ready["approved"] is False
    assert ready["edited"] is False
    assert ready["rubric_revision"] == 2
    assert (
        client.get(
            f"/public/submissions/{graded.json()['id']}",
            params={"access_token": graded.json()["access_token"]},
        ).json()["status"]
        == "done"
    )
    waiting = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": "Ещё один ответ."},
    )
    assert (
        client.get(
            f"/public/submissions/{waiting.json()['id']}",
            params={"access_token": waiting.json()["access_token"]},
        ).json()["waiting_for_rubric"]
        is True
    )

    client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    bumped = client.patch(
        f"/api/tasks/{task['id']}",
        json={"text": "Новое условие: найдите TC ещё раз."},
        headers=_auth(token),
    )
    assert bumped.status_code == 200, bumped.text
    assert bumped.json()["version"] == 2
    draft = client.get(f"/api/tasks/{task['id']}/rubric", headers=_auth(token)).json()
    assert draft["task_version"] == 2
    assert draft["approved"] is False
    assert draft["edited"] is False
    assert draft["rubric_revision"] == 1
    held = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    assert (
        client.get(
            f"/public/submissions/{held.json()['id']}",
            params={"access_token": held.json()["access_token"]},
        ).json()["status"]
        == "queued"
    )


def test_regrade_misses_the_cache_when_the_rubric_revision_changes(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, factory = api
    provider = MockLLMProvider(script=[_rubric_json(), *_grade_script(), *_grade_script()])
    token = _register(client)
    task = _create(client, token, provider)
    client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    posted = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    assert (
        client.get(
            f"/public/submissions/{posted.json()['id']}",
            params={"access_token": posted.json()["access_token"]},
        ).json()["status"]
        == "done"
    )
    calls_after_grade = len(provider.calls)
    repeated = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    assert (
        client.get(
            f"/public/submissions/{repeated.json()['id']}",
            params={"access_token": repeated.json()["access_token"]},
        ).json()["status"]
        == "done"
    )
    assert len(provider.calls) == calls_after_grade

    current = client.get(f"/api/tasks/{task['id']}/rubric", headers=_auth(token)).json()
    edited = current["rubric"]
    edited["checkpoints"][1]["title"] = "Сдвиг после правки"
    saved = client.put(
        f"/api/tasks/{task['id']}/rubric",
        json={"rubric": edited},
        headers=_auth(token),
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["rubric_revision"] == 2
    assert len(provider.calls) == calls_after_grade

    held = client.post(f"/api/submissions/{posted.json()['id']}/regrade", headers=_auth(token))
    assert held.status_code == 202, held.text
    assert held.json()["status"] == "queued"
    assert held.json()["id"] == posted.json()["id"]
    still = client.get(
        f"/public/submissions/{posted.json()['id']}",
        params={"access_token": posted.json()["access_token"]},
    )
    assert still.json()["status"] == "queued"
    assert still.json()["waiting_for_rubric"] is True
    assert still.json()["score"] is None
    assert len(provider.calls) == calls_after_grade

    client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    redone = client.get(
        f"/public/submissions/{posted.json()['id']}",
        params={"access_token": posted.json()["access_token"]},
    )
    assert redone.json()["status"] == "done"
    assert len(provider.calls) == calls_after_grade + 3

    calls_after_regrade = len(provider.calls)
    fresh = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    assert (
        client.get(
            f"/public/submissions/{fresh.json()['id']}",
            params={"access_token": fresh.json()["access_token"]},
        ).json()["status"]
        == "done"
    )
    assert len(provider.calls) == calls_after_regrade

    with factory() as session:
        revisions = set(session.scalars(select(GradingResult.rubric_revision)).all())
    assert revisions == {1, 2}


def test_other_teachers_cannot_edit_or_regrade(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    provider = MockLLMProvider(script=[_rubric_json(), *_grade_script()])
    token = _register(client)
    task = _create(client, token, provider)
    client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=_auth(token))
    posted = client.post(
        f"/public/tasks/{task['share_token']}/submissions",
        json={"student_name": "Петров", "text": _STUDENT},
    )
    other = client.post(
        "/api/auth/register",
        json={"email": "other@example.com", "password": "correct-horse", "name": "Борис"},
    )
    headers = _auth(other.json()["access_token"])
    rubric = _valid_rubric()
    assert (
        client.put(
            f"/api/tasks/{task['id']}/rubric",
            json={"rubric": rubric},
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        client.post(f"/api/tasks/{task['id']}/rubric/approve", headers=headers).status_code == 404
    )
    assert (
        client.post(f"/api/submissions/{posted.json()['id']}/regrade", headers=headers).status_code
        == 404
    )
    assert client.put(f"/api/tasks/{task['id']}/rubric", json={"rubric": rubric}).status_code == 401


def test_builder_and_teacher_share_the_structural_message() -> None:
    from app.grading.contracts import Checkpoint, CheckpointType, Rubric
    from app.grading.rubric_builder import _structural_error
    from app.grading.rubric_validation import structural_issues

    checkpoints = [
        Checkpoint(
            id="tc",
            title="TC",
            type=CheckpointType.NUMERIC,
            max_score=2,
            depends_on=["tc"],
        )
    ]
    message = _structural_error(checkpoints)
    assert message is not None
    assert message == structural_issues(checkpoints)[0].message
    assert "depends on itself" in message
    rubric = Rubric(
        max_score=3,
        checkpoints=[
            Checkpoint(id="tc", title="TC", type=CheckpointType.NUMERIC, max_score=2),
            Checkpoint(
                id="shift",
                title="Сдвиг",
                type=CheckpointType.ECONOMIC_LOGIC,
                max_score=1,
            ),
        ],
    )
    from app.grading.rubric_validation import validate_teacher_rubric

    assert validate_teacher_rubric(rubric.model_dump(mode="json"), task_max_score=3) == []
