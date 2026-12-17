# taskChecker

Teachers publish economics tasks. Students open a share link and submit a solution. Grading is split into a deterministic check and three GigaChat stages (rubric, normalization, logic, arbitration). Module boundaries and JSON contracts are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Stage implementations are stubs (`NotImplementedError`) except the health check, teacher auth, the task API, the database schema, the contracts, the mock LLM, the hash / quote helpers, and `complete_structured`. Endpoint list: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (API section).

## Run

```bash
cp .env.example .env
docker compose up --build
```

- API: http://localhost:8000/health
- UI: http://localhost:5173
- Postgres: localhost:5432 (`taskchecker` / `taskchecker`)

Put the GigaChat authorization key in `GIGACHAT_CREDENTIALS`. `create_llm_provider()` uses `GigaChatProvider` when that variable is set and `MockLLMProvider` otherwise. Tests and CI leave it empty and do not call the network. Optional: `GIGACHAT_SCOPE` (default `GIGACHAT_API_PERS`) and `GIGACHAT_SSL_VERIFY` (`true`, `false`, or a path to the MinDigit/Sber CA bundle).

## Tests

```bash
cd backend
pip install -e ".[dev]"
ruff check .
pytest
```

```bash
cd frontend
npm ci
npm run build
```
