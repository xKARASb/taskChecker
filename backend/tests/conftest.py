import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("GIGACHAT_CREDENTIALS", "")
os.environ.setdefault("GIGACHAT_MODEL_FAST", "mock-fast")
os.environ.setdefault("GIGACHAT_MODEL_STRONG", "mock-strong")
os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret")
