from app.config import get_settings
from app.llm.base import ModelRole


def test_settings_read_model_env(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("GIGACHAT_CREDENTIALS", "test-key")
    monkeypatch.setenv("GIGACHAT_MODEL_FAST", "fast-model")
    monkeypatch.setenv("GIGACHAT_MODEL_STRONG", "strong-model")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.gigachat_credentials == "test-key"
    assert settings.model_name(ModelRole.FAST) == "fast-model"
    assert settings.model_name(ModelRole.STRONG) == "strong-model"
    get_settings.cache_clear()
