"""Password hashing and teacher access tokens.

Passwords are Argon2id. Tokens are JWTs signed with ``Settings.jwt_secret``.
The stored hash is never returned by the API.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt import InvalidTokenError

from app.config import get_settings

# OWASP argon2id baseline: 19 MiB, two iterations, one lane.
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_DUMMY_PASSWORD_HASH = _hasher.hash("dummy-password-not-used")


class TokenError(Exception):
    """The access token is missing, expired, or not a teacher id."""


def hash_password(password: str) -> str:
    hashed = _hasher.hash(password)
    if len(hashed) > 255:
        raise RuntimeError("password hash exceeds teachers.password_hash")
    return hashed


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def dummy_password_hash() -> str:
    """Hash compared when the email is unknown, so login timing stays similar."""

    return _DUMMY_PASSWORD_HASH


def create_access_token(teacher_id: UUID) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(teacher_id),
        "iat": int(now.timestamp()),
        "exp": now + timedelta(seconds=settings.jwt_ttl_seconds),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    if not isinstance(token, str):
        raise RuntimeError("JWT encoder returned bytes")
    return token


def teacher_id_from_token(token: str) -> UUID:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        subject = payload["sub"]
        if not isinstance(subject, str):
            raise TokenError
        return UUID(subject)
    except (InvalidTokenError, ValueError, KeyError) as exc:
        raise TokenError from exc
