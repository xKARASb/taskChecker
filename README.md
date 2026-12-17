# taskChecker

Teachers publish economics tasks. Students open a share link and submit a solution. Grading is split into a deterministic check and three GigaChat stages (rubric, normalization, logic, arbitration). Module boundaries and JSON contracts are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Stage 3A (`grade_deterministic`) scores numbers, units, and formulas in Python. Stage 3B (`grade_logic`) scores economic logic from quotes in the submission. Rubric build, normalization, arbitration, and `run_pipeline` are implemented. Endpoint list: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (API section).

## Run

```bash
cp .env.example .env
docker compose up --build
```

- API: http://localhost:8000/health
- UI: http://localhost:5173
- Postgres: localhost:5432 (`taskchecker` / `taskchecker`)

Put the GigaChat authorization key in `GIGACHAT_CREDENTIALS`. `create_llm_provider()` uses `GigaChatProvider` when that variable is set and `MockLLMProvider` otherwise. Tests and CI leave it empty and do not call the network. `GIGACHAT_SCOPE` defaults to `GIGACHAT_API_PERS`.

`GIGACHAT_SSL_VERIFY` defaults to `app/certs/russian-trusted-root-ca.pem`, the Russian Trusted Root CA (НУЦ Минцифры) from [gu-st.ru](https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt). GigaChat's certificate chain is signed by that root, which is not in the usual public trust store. The backend image also installs the same file into the system CA store. Set the variable to `true` to verify with the default trust store plus this root, or to `false` to turn verification off.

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
npm test
npm run build
```

`backend/scripts/live_eval.py` grades the economics fixtures through `run_pipeline` when `GIGACHAT_CREDENTIALS` is set, and prints expected versus actual scores. With the variable empty it skips and exits 0. Pytest does not run it, and it does not print the key.

```bash
cd backend
python scripts/live_eval.py
```
