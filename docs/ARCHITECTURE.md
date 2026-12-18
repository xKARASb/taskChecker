# taskChecker architecture

Teachers register, write an economics task (statement, reference solution, max score, optional guidelines), and share a link. A student opens the link, types a name, and submits a solution. Grading is four stages, not one prompt. This document is the contract for those stages. Implementations that are still stubs raise `NotImplementedError`.

## Layout

```
backend/app/
  main.py                 create_app(), CORS, mounts api_router
  config.py               Settings from the environment
  api/router.py           include feature routers here, one line each
  api/health.py           GET /health
  api/auth.py             POST /api/auth/register, POST /api/auth/login, GET /api/auth/me
  api/tasks.py            teacher task CRUD; GET /public/tasks/{share_token}
  api/deps.py             bearer token to Teacher
  api/schemas.py          auth and task bodies
  api/rubric_hook.py      schedule_rubric_build (background get_or_build_rubric)
  api/rubrics.py          rubric status, PUT edit, rebuild, approve
  api/submissions.py      student submit + poll, teacher submission views
  api/grading_jobs.py     background rubric build and submission grading
  auth/security.py        Argon2id passwords, JWT access tokens
  db/models.py            Teacher, Task, Rubric, Submission, GradingResult
  db/session.py           sync engine, get_db()
  db/rubric_store.py      get_or_build_rubric for one task version
  db/grading_cache.py     GradingCache adapter (session per get/put)
  llm/base.py             LLMProvider, request/response, errors
  llm/mock.py             MockLLMProvider
  llm/gigachat.py         GigaChatProvider (OAuth, backoff)
  llm/factory.py          create_llm_provider
  llm/structured.py       strict JSON helper for the four grading agents
  grading/contracts.py    Pydantic documents for every stage
  grading/hashing.py      normalized_submission_hash (implemented)
  grading/safety.py       student-text wrapping and quote check (implemented)
  grading/rubric_builder.py
  grading/normalizer.py
  grading/deterministic.py
  grading/logic_grader.py
  grading/arbiter.py
  grading/pipeline.py
backend/alembic/          migration 74e9423d53e7_initial
frontend/                 Vite + React + TypeScript. Routes and API client (frontend/README.md)
```

Business HTTP routes use their own prefixes (`/api/auth`, `/api/tasks`, `/api/submissions`). Register them in `app/api/router.py`. Leave `GET /health` at the root. It does not touch the database.

The ORM `Rubric` row and the Pydantic `Rubric` document share a name. At call sites:

```python
from app.db.models import Rubric as RubricRow
from app.grading.contracts import Rubric
```

Grading modules do not import SQLAlchemy. The HTTP layer maps a `Task` row to `TaskGradingInput` and adapts `GradingCache`.

## Configuration

`app.config.Settings` (pydantic-settings). `get_settings()` is cached; tests call `get_settings.cache_clear()`.

| Env | Role |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy URL. Postgres in Compose (`postgresql+psycopg://...`), SQLite in tests. |
| `GIGACHAT_CREDENTIALS` | Authorization key. Empty in CI. Never log it. |
| `GIGACHAT_SCOPE` | OAuth scope. Default `GIGACHAT_API_PERS`. |
| `GIGACHAT_MODEL_FAST` | Normalization. `Settings.model_name(ModelRole.FAST)`. |
| `GIGACHAT_MODEL_STRONG` | Rubric builder, logic grader, arbiter. `ModelRole.STRONG`. |
| `GIGACHAT_AUTH_URL` | Token endpoint. Default `https://ngw.devices.sberbank.ru:9443/api/v2/oauth`. |
| `GIGACHAT_BASE_URL` | Chat API. Default `https://api.giga.chat/v1`. |
| `GIGACHAT_SSL_VERIFY` | Default `app/certs/russian-trusted-root-ca.pem` (bundled Минцифры root). `true` adds that root to the default trust store. `false` disables verification. |
| `CORS_ORIGINS` | Comma-separated browser origins. |
| `JWT_SECRET`, `JWT_ALGORITHM`, `JWT_TTL_SECONDS` | Teacher auth. Defaults exist so the process boots; replace the secret outside local dev. |

Model routing stays in config. Stages receive the resolved model id string; they do not read the environment themselves.

## Database

Sync SQLAlchemy 2. UUIDs are primary keys. JSON columns are JSON on SQLite and JSONB on Postgres. Enum values are stored as their lowercase strings (`practice`, not `PRACTICE`) via `native_enum=False`.

**Teacher** (`teachers`): `email` unique, `password_hash`, `name`. Students are not rows.

**Task** (`tasks`): `teacher_id`, `title`, `text` (the problem), `reference_solution`, `max_score`, `guidelines` nullable, `version` (starts at 1), `share_token` unique (generate with `secrets.token_urlsafe(32)`), `grading_mode` (`practice` \| `exam`), `tolerance_abs` and `tolerance_rel` (default `0.01`, null means that bound is off), `ecf_policy` (`full_score` \| `zero`, default `full_score`), `score_decimals` (default 2).

Bump `version` when the statement, reference, max score, guidelines, grading mode, tolerances, ECF policy, or `score_decimals` change. Title and share token do not bump it. A new version needs a new rubric row. Old submissions keep the version they were graded against.

**Rubric** (`rubrics`): `task_id`, `task_version`, `body` (the Pydantic `Rubric` JSON), `approved` (default false), `approved_at` nullable, `edited` (default false), `rubric_revision` (starts at 1). Unique on `(task_id, task_version)`. Written when a build succeeds or the teacher PUTs a rubric, not per submission. `get_or_build_rubric` inserts that row only after a successful build, unapproved and not edited. `schedule_rubric_build` calls it in the background on create, version bump, and rebuild. A version bump or rebuild stores a new unapproved draft; rebuild increments `rubric_revision` so old cache rows miss. A teacher PUT sets `edited`, clears approval, and increments `rubric_revision`.

**RubricJob** (`rubric_jobs`): one row per `(task_id, task_version)` with `status` (`pending` \| `ready` \| `needs_manual_review` \| `failed`), `error`, and `rubric_revision` (the draft number the next build will store). Failed builds are not stored on `rubrics`. The teacher rubric endpoint reads the `rubrics` row first (ready, unless the job is still `needs_manual_review`, in which case the body is returned with that status) and otherwise this job.

**GradingResult** (`grading_results`): cache key `(task_id, task_version, rubric_revision, normalized_hash)` unique. `report` is the `FinalReport` JSON, plus `final_score` and `needs_manual_review`. An edited rubric never reuses a report stored for an older revision.

**Submission** (`submissions`): `student_name`, `text` (untrusted, the quote source of truth), `status` (`pending`, `grading`, `graded`, `needs_manual_review`, `failed`), `normalized_hash` nullable, `access_token` nullable unique (student poll secret), `grading_result_id` nullable, `ON DELETE SET NULL`. The HTTP API maps those statuses to `queued`, `processing`, `done`, `needs_manual_review`, `failed`.

Deleting a task cascades to rubrics, rubric jobs, submissions, and grading results.

## API

Teacher auth, task management, rubric status, and submissions. `GET /health` stays at the root and does not use the database.

Passwords are hashed with Argon2id (`time_cost=2`, `memory_cost=19456`, `parallelism=1`) and stored in `teachers.password_hash`. Responses never include the hash. Access tokens are JWTs (`JWT_SECRET`, `JWT_ALGORITHM`, `JWT_TTL_SECONDS`) whose `sub` is the teacher id. Send `Authorization: Bearer <access_token>` on every teacher route except register and login. Email is stored lowercase.

| Method | Path | Auth | Behavior |
| --- | --- | --- | --- |
| POST | `/api/auth/register` | no | Body: `email`, `password` (8–128), `name`. 201 `{access_token, token_type: "bearer", teacher: {id, email, name}}`. 409 if the email is taken. |
| POST | `/api/auth/login` | no | Body: `email`, `password`. 200 with the same shape. 401 `Invalid email or password` for an unknown email or a bad password. |
| GET | `/api/auth/me` | yes | `{id, email, name}` for the token's teacher. 401 if the token is missing, expired, or unknown. |
| POST | `/api/tasks` | yes | Create a task. Body: `title`, `text`, `reference_solution`, `max_score` (> 0), optional `guidelines`, `grading_mode` (`practice` \| `exam`, default `practice`), `tolerance_abs` and `tolerance_rel` (default `0.01`; `null` turns that bound off), `ecf_policy` (`full_score` \| `zero`, default `full_score`), `score_decimals` (0–6, default 2). `version` starts at 1. `share_token` is `secrets.token_urlsafe(32)` and is not accepted from the client. 201 returns the teacher task view. |
| GET | `/api/tasks` | yes | Tasks owned by the caller, newest first. |
| GET | `/api/tasks/{task_id}` | yes | Teacher view, including `reference_solution` and grading settings. 404 for a missing id or another teacher's task. |
| PATCH | `/api/tasks/{task_id}` | yes | Partial update. Omitted fields stay. `guidelines`, `tolerance_abs`, and `tolerance_rel` may be set to `null`. Bumps `version` when `text`, `reference_solution`, `max_score`, `guidelines`, `grading_mode`, `tolerance_abs`, `tolerance_rel`, `ecf_policy`, or `score_decimals` actually change. Title does not. |
| DELETE | `/api/tasks/{task_id}` | yes | 204. Cascades. 404 when the caller does not own the task. |
| GET | `/public/tasks/{share_token}` | no | Student view only: `id`, `title`, `text`, `max_score`, `grading_mode`, `share_token`. Never `reference_solution`, `guidelines`, tolerances, ECF policy, the teacher, or a rubric. 404 when the token is unknown. |
| POST | `/public/tasks/{share_token}/submissions` | no | Body `{student_name, text}`. 202 `{id, access_token, status: "queued"}`. Grades in the background only when the current rubric is approved. Until then the row stays `queued`. |
| GET | `/public/submissions/{id}` | access_token query | Student-safe status, score, feedback string, criteria, `waiting_for_rubric`. No reference solution. Wrong token is 404. `waiting_for_rubric` is true while the submission is still queued because the current rubric is not approved. |
| GET | `/api/tasks/{task_id}/rubric` | yes | `{task_version, status, rubric, error, approved, approved_at, edited, rubric_revision}` for the current version. |
| PUT | `/api/tasks/{task_id}/rubric` | yes | Body `{rubric}` (Rubric JSON). No model call. 200 with the same shape, `approved` false, `edited` true, `rubric_revision` increased by one. 422 `{errors: [{path, message}]}` from the builder's Python post-validation: unique ids, `depends_on` earlier and acyclic, checkpoint scores sum to the task max score, valid types, sympy-parsable formulas, distinct quantity names. |
| POST | `/api/tasks/{task_id}/rubric/rebuild` | yes | 202. Deletes the cached body and builds a new unapproved draft. |
| POST | `/api/tasks/{task_id}/rubric/approve` | yes | 200 with the same shape and `approved` true. Grades every queued submission for the task. 409 when the status is not `ready` or `needs_manual_review` with a rubric body. |
| GET | `/api/tasks/{task_id}/submissions` | yes | List for the owner, including `waiting_for_rubric`. |
| GET | `/api/submissions/{id}` | yes | Full report for the owner. |
| POST | `/api/submissions/{id}/regrade` | yes | 202 `{id, status: "queued"}`. Clears the stored grade and grades again when the rubric is approved; otherwise the submission stays queued. |

The teacher task view is `id`, `title`, `text`, `reference_solution`, `max_score`, `guidelines`, `version`, `share_token`, `grading_mode`, `tolerance_abs`, `tolerance_rel`, `ecf_policy`, `score_decimals`, `created_at`, `updated_at`. It does not include a rubric.

`schedule_rubric_build(task_id, task_version, background_tasks=None, rubric_revision=None)` in `app/api/rubric_hook.py` runs after create, after a version bump, and on rebuild. It marks a rubric job pending, then calls `get_or_build_rubric` (`app/db/rubric_store.py`) on a background task with `shared_llm_provider()` (GigaChat when credentials are set, otherwise the mock). Do not build a rubric from `run_pipeline`. A new task version starts at `rubric_revision` 1, unapproved. Rebuild passes the next revision and deletes the previous body first. Grading loads the approved row; it does not call the model to build or edit a rubric.

Student and teacher submission routes, plus rubric status, are in `api/submissions.py` and `api/rubrics.py`. Grading runs in a background task after the teacher approves the current rubric, and again for queued rows inside `POST .../rubric/approve`. Until then a submission stays `queued` and the student poll and the teacher list set `waiting_for_rubric`. An identical resubmission of the same text for the same task version and rubric revision reuses the stored report and does not call a model. `PUT .../rubric` reuses `validate_teacher_rubric` (`app/grading/rubric_validation.py`), the same structural and formula checks the builder runs after its repairs, and returns every issue as 422 `{errors: [{path, message}]}`. `NormalizationFailed` and other grading exceptions are stored as `needs_manual_review` or `failed` and do not fail the HTTP request.

## LLM boundary

```text
LLMProvider.complete(request: LLMRequest) -> LLMResponse
```

`LLMRequest`: `messages` (`system` \| `user` \| `assistant`), optional `model`, `temperature` (grading stays in 0.0–0.2), optional `json_schema` hint. `LLMResponse.content` is a string. Callers validate it with the Pydantic models. Transport failures raise `LLMRateLimitError` (optional `retry_after_seconds`), `LLMTimeoutError`, or `LLMNetworkError`.

`MockLLMProvider(script=[...], default="{}")` replays scripted strings and records `calls`. CI uses it when `GIGACHAT_CREDENTIALS` is empty.

`GigaChatProvider` implements the same `complete` signature. `create_llm_provider()` returns it when credentials are set, and `MockLLMProvider` otherwise. Reuse one provider so the OAuth token cache is shared.

Token fetch is `POST` to `GIGACHAT_AUTH_URL` with `Authorization: Basic <key>`, a fresh `RqUID`, and `scope` (default `GIGACHAT_API_PERS`). The access token is cached until `expires_at` minus `GIGACHAT_TOKEN_SKEW_SECONDS` (default 60). `expires_at` may be unix seconds or milliseconds. A chat `401` drops that token and fetches once more.

Chat is `POST {GIGACHAT_BASE_URL}/chat/completions` with `temperature` taken from the request. `request.model` is either a GigaChat model id or a `ModelRole` value (`fast` / `strong`), resolved through `Settings.model_name`. An omitted model uses `ModelRole.STRONG`. When `json_schema` is set it is sent as `response_format.type=json_schema`.

Retries cover HTTP 429, HTTP 5xx, timeouts, and network errors: up to `GIGACHAT_MAX_RETRIES` extra attempts (default 3), delay `uniform(0, min(cap, base * 2^attempt))`. A `Retry-After` value (delta-seconds or HTTP-date) is the delay instead. Exhausted calls raise `LLMRateLimitError` (with `retry_after_seconds` when the header was present), `LLMTimeoutError`, or `LLMNetworkError`. Other 4xx responses raise `LLMError` and are not retried. TLS verification uses the bundled Russian Trusted Root CA at `app/certs/russian-trusted-root-ca.pem` (SHA-256 `D2:6D:2D:02:31:B7:C3:9F:92:CC:73:85:12:BA:54:10:35:19:E4:40:5D:68:B5:BD:70:3E:97:88:CA:8E:CF:31`, source `https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt`). The backend image also installs that file into the system CA store. Credentials and tokens are not written into errors.

`app.llm.structured.complete_structured` is the call the four grading agents share. It takes the provider, a `ModelRole`, a system prompt, user content, and a Pydantic model. The system prompt starts with `INJECTION_SAFETY_PREAMBLE` and includes the model's JSON Schema. The helper extracts JSON from code fences or surrounding text, validates it, and on failure retries with that validation error (`retries`, default 1 extra attempt). Temperature defaults to 0.1 and stays in 0.0–0.2. When the retries are exhausted it returns `StructuredResult` with `value=None`, `needs_manual_review=True`, and `error` set to the last failure. It does not return a partial score. Pass the raw submission as `student_text`; the helper wraps it with `wrap_student_submission`.

## Grading contracts

All models use `extra="forbid"`. Checkpoint ids are unique. `depends_on` may name only earlier checkpoints in the list.

**Checkpoint** fields: `id`, `title`, `type` (`numeric` \| `formula` \| `economic_logic` \| `hybrid`), `max_score`, `depends_on`, `expected_values` (`quantity`, `value`, `unit`), `expected_formula`, `rubric_criteria`, `common_mistakes`, optional `tolerance_abs` / `tolerance_rel` overrides, and for hybrid both `deterministic_max_score` and `logic_max_score` (they must sum to `max_score`). Numeric and formula checkpoints have no logic points. Economic-logic checkpoints have no deterministic points. Use `deterministic_points(checkpoint)` and `logic_points(checkpoint)`.

**Rubric**: `checkpoints`, `entities` (notation the normalizer looks for), `max_score`. The checkpoint scores sum to `max_score`.

**NormalizedSubmission**: `numbers` (`raw_text`, `value`, `unit`, `normalized_value`, `normalized_unit`, optional `checkpoint_id`, `quantity`), `formulas` (`expression`, `notation`), `claims` (`claim`, exact `quote`), optional `content_hash`.

**DeterministicResult**: `checkpoints[]` of `CheckpointDeterministicResult` (`checkpoint_id`, `status`, `score`, `max_score`, `cascade_from`, `method_correct`, `numeric_correct`, `formula_correct`, `detail`). `status` is `correct` \| `incorrect` \| `partial` \| `methodologically_correct` \| `skipped` \| `needs_manual_review`. One row per rubric checkpoint, same order. `max_score` here is `deterministic_points`.

**LogicGrade**: `points[]` of `LogicPointGrade` (`checkpoint_id`, `score`, `max_score`, `quote`, `justification`, `status`) and `needs_manual_review`. A positive score requires a non-blank quote. Only economic-logic and hybrid checkpoints appear. `max_score` is `logic_points`.

**FinalReport**: `breakdown[]` of `CriterionBreakdown` (`checkpoint_id`, `title`, `score`, `max_score`, `status`, `cascade`), `final_score`, `max_score`, `feedback[]` of `FeedbackItem` (`checkpoint_id`, `what_is_right`, `error_kind`, `where`, `review_topic`), `needs_manual_review`, `spoiler_included`. `error_kind` is `none` \| `method` \| `formula` \| `arithmetic` \| `economic_conclusion`. This JSON is `GradingResult.report`.

**TaskGradingInput**: the ORM-free pipeline input (`task_id`, `version`, `text`, `reference_solution`, `max_score`, `guidelines`, `grading_mode`, tolerances, `ecf_policy`, `score_decimals`, `rubric`).

Example rubric body:

```json
{
  "max_score": 5,
  "entities": ["TC", "MC", "Q"],
  "checkpoints": [
    {
      "id": "tc",
      "title": "Общие издержки",
      "type": "numeric",
      "max_score": 2,
      "depends_on": [],
      "expected_values": [{"quantity": "TC", "value": 150, "unit": "руб."}],
      "common_mistakes": ["забыли постоянные издержки"]
    },
    {
      "id": "mc",
      "title": "Предельные издержки",
      "type": "hybrid",
      "max_score": 3,
      "deterministic_max_score": 2,
      "logic_max_score": 1,
      "depends_on": ["tc"],
      "expected_values": [{"quantity": "MC", "value": 10, "unit": "руб."}],
      "expected_formula": "MC = dTC/dQ",
      "rubric_criteria": ["верно объясняет, что MC — производная TC"]
    }
  ]
}
```

## Stage behavior

**1. `build_rubric`** (`rubric_builder.py`). Offline, on task create/update. Strong model, temperature `0.1`. Sees the task text, reference, max score, guidelines. Does not see student work. Returns `RubricBuildResult` (`rubric`, `needs_manual_review`, `error`). Python checks unique ids and earlier-only `depends_on` (no forward refs or cycles). If checkpoint scores are positive but do not sum to the task max score, they are rescaled (hybrid parts keep their ratio). A draft that still fails, or scores that cannot be rescaled, is `needs_manual_review` with `rubric=None`. `get_or_build_rubric` (`db/rubric_store.py`) reads `rubrics` for `(task_id, task_version)` and inserts `body` only after a successful build. A later call for that pair does not call the model. Sessions open only around the read and the insert. `run_pipeline` does not build a rubric. Grading reads the approved `rubrics` row for the current version and does not call the model to build one. A hit on `(task_id, task_version)` does not call the model. The structural and formula checks live in `app/grading/rubric_validation.py` and are shared with the teacher PUT.

**2. `normalize_submission`** (`normalizer.py`). Fast model, temperature 0.0, once per submission. Pass the student text as `student_text` to `complete_structured`, which wraps it with `wrap_student_submission` (`<student_submission>` ... `</student_submission>`). Closing tags inside the student text are escaped so the wrapper cannot be closed early. System prompts treat the inside as data, not instructions. The user message lists entities and checkpoint ids, titles, and quantity names. It does not include expected values, expected formulas, criteria, or common mistakes. Python then drops any `raw_text` or `quote` that `quote_in_submission` does not find, and converts recognized units (`0.25` vs `25%`, `тыс.` / `млн` / `млрд руб.` vs `руб.`) into the canonical unit from `expected_values`. `content_hash` is `normalized_submission_hash` of that result. If validation still fails after the shared retry, raise `NormalizationFailed` with `needs_manual_review=True` on the exception. Do not return an empty document for that failure: an empty document is a real extraction and would be cacheable. The deterministic layer must not parse units again.

**3A. `grade_deterministic`** (`deterministic.py`). Pure Python. No model.

- Tolerance: checkpoint override if set, else the task value. A null bound is not applied. If both absolute and relative bounds apply, the number passes when it sits inside either (the wider one). If neither applies, require an exact match.
- Compare `normalized_value` to `expected_values`. Formulas use sympy equivalence after notation is aligned, not string equality.
- Walk checkpoints in rubric order. If a dependency is numerically wrong but this step's method is right on the student's own intermediate value, set `method_correct=True`, `numeric_correct=False`, `status=methodologically_correct`, and `cascade_from` to those ids. `ecf_policy=full_score` awards `deterministic_points`. `ecf_policy=zero` awards 0.
- Economic-logic rows get score 0 and `status=skipped`.

**3B. `grade_logic`** (`logic_grader.py`). Strong model. Only economic-logic and hybrid checkpoints. Score only with a quote that `quote_in_submission` finds in the raw submission (case-sensitive, no fuzzy match) plus a short justification. Otherwise score 0. Do not send the full reference. If validation still fails after the shared retry, return `needs_manual_review=True` and no positive scores.

**4. `arbitrate`** (`arbiter.py`). Scores are computed in Python from 3A, 3B, and the rubric. One breakdown row per checkpoint; `cascade` follows `cascade_from`. `final_score` is the sum, rounded half up to `score_decimals`, and not above `max_score`. The strong model, at low temperature, writes only the Russian feedback via `complete_structured` (what is right, the error kind, where it is, and the topic to review). It does not emit `FinalReport` and does not receive the raw submission. `practice` never includes expected final values or reference formulas (`spoiler_included=False`); a guard retries once and then strips leaked numbers and formula fragments. `exam` (exam or post-deadline) may append those rubric values, and then `spoiler_included=True`. The full teacher write-up is not an input of this function. If the model fails, feedback is a Russian template built from the structured results and `needs_manual_review` is set. Also preserve `needs_manual_review` from 3B and from any step already flagged for review.

**`run_pipeline`** (`pipeline.py`). No database imports.

1. `ValueError` if `task.rubric` is missing.
2. Normalize with the fast model.
3. `normalized_submission_hash`. Object keys are sorted, list order is kept, `content_hash` is excluded. The hash is SHA-256 hex (64 chars).
4. `cache.get(task_id, task_version, rubric_revision, hash)`. A hit returns that `FinalReport` and skips 3A, 3B, and 4. A different `rubric_revision` is a miss.
5. Otherwise 3A, 3B, 4, then `cache.put`. A duplicate key keeps the row already stored. `needs_manual_review` from 3A or 3B is kept on the report.
6. `cache is None` grades and does not persist.

The return value is `PipelineResult` (`report`, `normalized_hash`) so the submission row can store the cache key. `NormalizationFailed` propagates and is not cached.

`GradingCache.get` / `GradingCache.put` are synchronous. `SqlGradingCache` in `app/db/grading_cache.py` opens a session only for that call, not across `await`s. Do not send the student name to a model.

Student text is untrusted on every stage that still needs it. Temperature for grading calls stays in 0.0–0.2.

## What not to change lightly

- Contract field names and enum string values. Stored JSON and the cache hash depend on them.
- `LLMProvider.complete` and `GradingCache`.
- The cache key `(task_id, task_version, rubric_revision, normalized_hash)`.
- The split "normalizer converts units, deterministic compares numbers".

Add columns or endpoints beside these. Replace a stub in place; do not invent a second pipeline entry point.
