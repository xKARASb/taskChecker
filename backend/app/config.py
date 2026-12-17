"""Runtime configuration.

Environment variables (see the repo ``.env.example``):

- ``DATABASE_URL``
- ``GIGACHAT_CREDENTIALS`` — authorization key, never logged
- ``GIGACHAT_MODEL_FAST`` — normalization
- ``GIGACHAT_MODEL_STRONG`` — rubric builder, logic grader, arbiter
- ``CORS_ORIGINS`` — comma-separated browser origins
- ``JWT_SECRET``, ``JWT_ALGORITHM``, ``JWT_TTL_SECONDS`` — teacher access tokens
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.llm.base import ModelRole


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://taskchecker:taskchecker@localhost:5432/taskchecker"
    gigachat_credentials: str = ""
    gigachat_model_fast: str = "GigaChat-2"
    gigachat_model_strong: str = "GigaChat-2-Pro"
    cors_origins: str = "http://localhost:5173"
    jwt_secret: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    jwt_ttl_seconds: int = 60 * 60 * 24

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    def model_name(self, role: ModelRole) -> str:
        if role is ModelRole.FAST:
            return self.gigachat_model_fast
        return self.gigachat_model_strong


@lru_cache
def get_settings() -> Settings:
    return Settings()
