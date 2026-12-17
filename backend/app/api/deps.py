"""Shared API dependencies."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import TokenError, teacher_id_from_token
from app.db.models import Teacher
from app.db.session import get_db

_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_teacher(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> Teacher:
    """Teacher identified by ``Authorization: Bearer``."""

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        teacher_id: UUID = teacher_id_from_token(credentials.credentials)
    except TokenError:
        raise _unauthorized() from None
    teacher = db.scalar(select(Teacher).where(Teacher.id == teacher_id))
    if teacher is None:
        raise _unauthorized()
    return teacher
