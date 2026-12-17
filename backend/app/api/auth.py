"""Teacher registration, login, and the current-teacher profile."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_teacher
from app.api.schemas import AuthResponse, LoginRequest, RegisterRequest, TeacherOut
from app.auth.security import (
    create_access_token,
    dummy_password_hash,
    hash_password,
    verify_password,
)
from app.db.models import Teacher
from app.db.session import get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _auth_response(teacher: Teacher) -> AuthResponse:
    return AuthResponse(
        access_token=create_access_token(teacher.id),
        teacher=TeacherOut.model_validate(teacher),
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
) -> AuthResponse:
    """Create a teacher account and return a JWT access token."""

    teacher = Teacher(
        email=body.email,
        password_hash=hash_password(body.password),
        name=body.name,
    )
    db.add(teacher)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        ) from None
    db.refresh(teacher)
    return _auth_response(teacher)


@router.post("/login", response_model=AuthResponse)
def login(
    body: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> AuthResponse:
    """Return a JWT access token for an existing teacher."""

    teacher = db.scalar(select(Teacher).where(Teacher.email == body.email))
    password_hash = teacher.password_hash if teacher is not None else dummy_password_hash()
    if teacher is None or not verify_password(body.password, password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    return _auth_response(teacher)


@router.get("/me", response_model=TeacherOut)
def me(teacher: Annotated[Teacher, Depends(get_current_teacher)]) -> Teacher:
    """Current teacher (``GET /api/auth/me``)."""

    return teacher
