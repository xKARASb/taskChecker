"""Runtime configuration.

Environment variables (see the repo ``.env.example``):

- ``DATABASE_URL``
- ``GIGACHAT_CREDENTIALS`` — authorization key, never logged
- ``GIGACHAT_SCOPE`` — OAuth scope (default ``GIGACHAT_API_PERS``)
- ``GIGACHAT_MODEL_FAST`` — normalization
- ``GIGACHAT_MODEL_STRONG`` — rubric builder, logic grader, arbiter
- ``GIGACHAT_AUTH_URL`` / ``GIGACHAT_BASE_URL`` — token and chat endpoints
- ``GIGACHAT_SSL_VERIFY`` — bundled Минцифры root (default), ``true``, or ``false``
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
    gigachat_scope: str = "GIGACHAT_API_PERS"
    gigachat_model_fast: str = "GigaChat-2"
    gigachat_model_strong: str = "GigaChat-2-Pro"
    gigachat_auth_url: str = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
    gigachat_base_url: str = "https://api.giga.chat/v1"
    # Bundled Russian Trusted Root CA, ``true`` (default store plus that root), or ``false``.
    gigachat_ssl_verify: str = "app/certs/russian-trusted-root-ca.pem"
    gigachat_timeout_seconds: float = 60.0
    gigachat_max_retries: int = 3
    gigachat_retry_base_seconds: float = 0.5
    gigachat_retry_max_seconds: float = 30.0
    gigachat_token_skew_seconds: float = 60.0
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
