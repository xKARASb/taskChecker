"""Teacher auth, task CRUD, and the public share view. SQLite, no LLM."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import jwt
import pytest
from app.api.rubric_hook import schedule_rubric_build
from app.config import get_settings
from app.db import models as db_models
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

_PASSWORD = "correct-horse"


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'api.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, factory
    app.dependency_overrides.clear()


def _register(client: TestClient, email: str = "ada@example.com", name: str = "Ада") -> dict:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": _PASSWORD, "name": name},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _task_body(**overrides: object) -> dict:
    body = {
        "title": "Издержки",
        "text": "Найдите TC и MC.",
        "reference_solution": "SECRET-REFERENCE-SOLUTION-99",
        "max_score": 5,
        "guidelines": "SECRET-GUIDELINES",
        "grading_mode": "practice",
        "tolerance_abs": 0.01,
        "tolerance_rel": 0.01,
        "ecf_policy": "full_score",
        "score_decimals": 2,
    }
    body.update(overrides)
    return body


def test_register_login_and_me(api: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, factory = api
    registered = _register(client, email="Ada@Example.com")
    assert registered["token_type"] == "bearer"
    assert registered["teacher"]["email"] == "ada@example.com"
    assert registered["teacher"]["name"] == "Ада"
    assert "password" not in registered["teacher"]

    me = client.get("/api/auth/me", headers=_auth(registered["access_token"]))
    assert me.status_code == 200
    assert me.json()["id"] == registered["teacher"]["id"]

    logged_in = client.post(
        "/api/auth/login",
        json={"email": "ada@example.com", "password": _PASSWORD},
    )
    assert logged_in.status_code == 200
    assert logged_in.json()["teacher"]["email"] == "ada@example.com"

    with factory() as session:
        teacher = session.scalar(select(db_models.Teacher))
        assert teacher is not None
        assert teacher.password_hash.startswith("$argon2id$")
        assert _PASSWORD not in teacher.password_hash


def test_register_rejects_duplicate_and_weak_password(
    api: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _factory = api
    _register(client)
    duplicate = client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": _PASSWORD, "name": "Другая"},
    )
    assert duplicate.status_code == 409
    weak = client.post(
        "/api/auth/register",
        json={"email": "new@example.com", "password": "short", "name": "Новая"},
    )
    assert weak.status_code == 422


def test_login_hides_which_field_was_wrong(api: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = api
    _register(client)
    wrong_password = client.post(
        "/api/auth/login",
        json={"email": "ada@example.com", "password": "not-the-password"},
    )
    unknown = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "not-the-password"},
    )
    assert wrong_password.status_code == 401
    assert unknown.status_code == 401
    assert wrong_password.json() == unknown.json()


def test_me_requires_a_valid_token(api: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = api
    registered = _register(client)
    missing = client.get("/api/auth/me")
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"].lower().startswith("bearer")

    secret = get_settings().jwt_secret
    forged = jwt.encode(
        {"sub": str(uuid4()), "exp": datetime.now(UTC) + timedelta(hours=1)},
        secret,
        algorithm="HS256",
    )
    assert client.get("/api/auth/me", headers=_auth(forged)).status_code == 401

    expired = jwt.encode(
        {
            "sub": registered["teacher"]["id"],
            "exp": datetime.now(UTC) - timedelta(seconds=10),
        },
        secret,
        algorithm="HS256",
    )
    assert client.get("/api/auth/me", headers=_auth(expired)).status_code == 401
    suffix = "bbbb" if registered["access_token"].endswith("aaaa") else "aaaa"
    tampered = registered["access_token"][:-4] + suffix
    assert client.get("/api/auth/me", headers=_auth(tampered)).status_code == 401


def test_create_list_and_public_view_hides_the_reference(
    api: tuple[TestClient, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = api
    calls: list[tuple[str, int]] = []

    def record(*, task_id: object, task_version: int, background_tasks: object = None) -> None:
        del background_tasks
        calls.append((str(task_id), task_version))

    monkeypatch.setattr("app.api.tasks.schedule_rubric_build", record)
    token = _register(client)["access_token"]
    created = client.post("/api/tasks", json=_task_body(), headers=_auth(token))
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["version"] == 1
    assert task["reference_solution"] == "SECRET-REFERENCE-SOLUTION-99"
    assert task["guidelines"] == "SECRET-GUIDELINES"
    assert task["grading_mode"] == "practice"
    assert task["ecf_policy"] == "full_score"
    assert len(task["share_token"]) >= 32
    assert calls == [(task["id"], 1)]

    listed = client.get("/api/tasks", headers=_auth(token))
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [task["id"]]

    public = client.get(f"/public/tasks/{task['share_token']}")
    assert public.status_code == 200
    assert set(public.json()) == {
        "id",
        "title",
        "text",
        "max_score",
        "grading_mode",
        "share_token",
    }
    assert "SECRET-REFERENCE-SOLUTION-99" not in public.text
    assert "SECRET-GUIDELINES" not in public.text
    assert "rubric" not in public.json()

    missing = client.get("/public/tasks/not-a-real-share-token")
    assert missing.status_code == 404

    with factory() as session:
        stored = session.scalar(select(func.count()).select_from(db_models.Rubric))
        assert stored == 0
        row = session.get(db_models.Task, UUID(task["id"]))
        assert row is not None
        assert row.share_token == task["share_token"]


def test_tasks_are_scoped_to_the_owner(api: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _factory = api
    owner = _register(client)["access_token"]
    other = _register(client, email="other@example.com", name="Борис")["access_token"]
    created = client.post("/api/tasks", json=_task_body(), headers=_auth(owner))
    task_id = created.json()["id"]
    share = created.json()["share_token"]

    assert client.get("/api/tasks", headers=_auth(other)).json() == []
    assert client.get(f"/api/tasks/{task_id}", headers=_auth(other)).status_code == 404
    assert client.get(f"/api/tasks/{task_id}").status_code == 401
    patched = client.patch(
        f"/api/tasks/{task_id}",
        json={"title": "Чужое"},
        headers=_auth(other),
    )
    assert patched.status_code == 404
    assert client.delete(f"/api/tasks/{task_id}", headers=_auth(other)).status_code == 404

    owned = client.get(f"/api/tasks/{task_id}", headers=_auth(owner))
    assert owned.status_code == 200
    assert owned.json()["title"] == "Издержки"

    second = client.post(
        "/api/tasks",
        json=_task_body(title="Вторая"),
        headers=_auth(owner),
    )
    assert second.status_code == 201
    assert second.json()["share_token"] != share

    assert client.delete(f"/api/tasks/{task_id}", headers=_auth(owner)).status_code == 204
    assert client.get(f"/api/tasks/{task_id}", headers=_auth(owner)).status_code == 404
    assert client.get(f"/public/tasks/{share}").status_code == 404


def test_version_bumps_only_when_grading_inputs_change(
    api: tuple[TestClient, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _factory = api
    calls: list[int] = []

    def record(*, task_id: object, task_version: int, background_tasks: object = None) -> None:
        del task_id, background_tasks
        calls.append(task_version)

    monkeypatch.setattr("app.api.tasks.schedule_rubric_build", record)
    token = _register(client)["access_token"]
    created = client.post("/api/tasks", json=_task_body(), headers=_auth(token))
    task_id = created.json()["id"]
    headers = _auth(token)

    def patch(payload: dict) -> dict:
        response = client.patch(f"/api/tasks/{task_id}", json=payload, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    assert patch({"title": "Новое название"})["version"] == 1
    assert patch({"text": "Найдите TC."})["version"] == 2
    assert patch({"reference_solution": "TC = 150"})["version"] == 3
    assert patch({"max_score": 10})["version"] == 4
    assert patch({"text": "Найдите TC."})["version"] == 4
    assert patch({"guidelines": "смотрите единицы"})["version"] == 5
    assert patch({"grading_mode": "exam"})["version"] == 6
    assert patch({"tolerance_abs": None})["version"] == 7
    assert patch({"tolerance_rel": 0.02})["version"] == 8
    assert patch({"ecf_policy": "zero"})["version"] == 9
    assert patch({"score_decimals": 0})["version"] == 10
    assert calls == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

    rejected = client.patch(f"/api/tasks/{task_id}", json={"max_score": 0}, headers=headers)
    assert rejected.status_code == 422
    current = client.get(f"/api/tasks/{task_id}", headers=headers)
    assert current.json()["version"] == 10
    assert current.json()["title"] == "Новое название"
    assert current.json()["grading_mode"] == "exam"
    assert current.json()["ecf_policy"] == "zero"
    assert current.json()["tolerance_abs"] is None
    assert schedule_rubric_build.__doc__ is not None
    assert "get_or_build_rubric" in schedule_rubric_build.__doc__
