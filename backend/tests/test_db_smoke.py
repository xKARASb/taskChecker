from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from app.db.base import Base
from app.db.models import GradingResult, Rubric, Submission, Task, Teacher
from app.grading.contracts import ECFPolicy, GradingMode, SubmissionStatus
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'models.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def test_models_roundtrip_and_cache_key(session: Session) -> None:
    teacher = Teacher(email="teacher@example.com", password_hash="hashed", name="Иванова")
    session.add(teacher)
    session.flush()
    task = Task(
        teacher_id=teacher.id,
        title="Издержки",
        text="Найдите TC и MC.",
        reference_solution="TC = 150, MC = 10.",
        max_score=5,
        share_token="share-token-1",
    )
    session.add(task)
    session.flush()
    assert task.version == 1
    assert task.grading_mode is GradingMode.PRACTICE
    assert task.ecf_policy is ECFPolicy.FULL_SCORE

    rubric = Rubric(
        task_id=task.id,
        task_version=task.version,
        body={"checkpoints": [], "entities": ["TC"], "max_score": 5},
    )
    result = GradingResult(
        task_id=task.id,
        task_version=task.version,
        normalized_hash="a" * 64,
        report={"final_score": 4, "max_score": 5, "breakdown": [], "feedback": []},
        final_score=4,
    )
    session.add_all([rubric, result])
    session.flush()
    submission = Submission(
        task_id=task.id,
        student_name="Петров",
        text="TC = 150",
        status=SubmissionStatus.GRADED,
        normalized_hash="a" * 64,
        grading_result_id=result.id,
    )
    session.add(submission)
    session.commit()

    stored_mode = session.execute(text("select grading_mode from tasks")).scalar_one()
    assert stored_mode == "practice"
    assert submission.grading_result is not None
    assert submission.grading_result.final_score == 4

    session.add(
        GradingResult(
            task_id=task.id,
            task_version=task.version,
            normalized_hash="a" * 64,
            report={"final_score": 1},
            final_score=1,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.add(
        GradingResult(
            task_id=task.id,
            task_version=task.version,
            rubric_revision=2,
            normalized_hash="a" * 64,
            report={"final_score": 2},
            final_score=2,
        )
    )
    session.commit()
    stored = session.execute(text("select count(*) from grading_results")).scalar_one()
    assert stored == 2


def test_alembic_upgrade_and_downgrade(tmp_path: Path) -> None:
    database = tmp_path / "app.db"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database}")
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    engine = create_engine(f"sqlite:///{database}")
    with engine.connect() as connection:
        tables = set(connection.execute(text("select name from sqlite_master where type='table'")))
    names = {row[0] for row in tables}
    assert {"teachers", "tasks", "rubrics", "submissions", "grading_results"} <= names
