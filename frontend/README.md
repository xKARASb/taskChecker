# taskChecker frontend

Russian UI shell for teachers and students. Vite, React 19, TypeScript, React Router.

## Scripts

```bash
npm ci
npm test
npm run dev
npm run build
```

Dev server: http://localhost:5173. Vite proxies `/api` and `/health` to http://localhost:8000. The nginx image does the same inside Compose (`frontend/nginx.conf` → `http://backend:8000`), so the UI can keep a relative API base.

## API client

`src/api/client.ts` calls `fetch`. `VITE_API_BASE_URL` defaults to `/api` (trailing slash stripped). Teacher routes are appended to that base. `GET /public/tasks/{share_token}` is not under `/api`: the client requests it from the same origin (`root: true`). If the base is an absolute URL such as `https://host/api`, that public call uses `https://host`.

Dev and the nginx image proxy `/api`, `/public`, and `/health` to the API. Copy `frontend/.env.example` to `frontend/.env` only when the API is not on that same origin under `/api`.

The JWT is stored in `localStorage` under `taskchecker.access_token` and sent as `Authorization: Bearer <token>`. A **401 on an authenticated request** clears the token and marks the session anonymous (protected pages then redirect to `/login`). Login and register send `auth: false`, so a 401 from bad credentials does not clear a token.

Shapes match the API section of `docs/ARCHITECTURE.md`. JSON, not form-urlencoded.

| Call | Client | HTTP |
| --- | --- | --- |
| Register | `registerTeacher` | `POST /api/auth/register` |
| Login | `loginTeacher` | `POST /api/auth/login` |
| Current teacher | `getMe` | `GET /api/auth/me` |
| List / create | `listTasks`, `createTask` | `GET` / `POST /api/tasks` |
| One task | `getTask`, `updateTask`, `deleteTask` | `GET` / `PATCH` / `DELETE /api/tasks/{task_id}` |
| Rubric | `getRubric`, `rebuildRubric` | `GET /api/tasks/{task_id}/rubric`, `POST /api/tasks/{task_id}/rubric/rebuild` |
| Submissions | `listSubmissions`, `getSubmission` | `GET /api/tasks/{task_id}/submissions`, `GET /api/submissions/{id}` |
| Share link | `getPublicTask` | `GET /public/tasks/{share_token}` |
| Submit solution | `createSubmission` | `POST /public/tasks/{share_token}/submissions` |
| Submission status | `getSubmission` | `GET /public/submissions/{id}?access_token=` |

`POST /api/auth/register` body: `email`, `password` (8–128), `name`. `201`:

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "teacher": { "id": "<uuid>", "email": "teacher@example.com", "name": "Иван Петров" }
}
```

`POST /api/auth/login` body: `email`, `password`. `200` with the same shape. `401` detail `Invalid email or password`. `409` on register when the email is taken.

`GET /api/auth/me` → `{id, email, name}`.

Teacher task JSON: `id`, `title`, `text`, `reference_solution`, `max_score`, `guidelines`, `version`, `share_token`, `grading_mode` (`practice` \| `exam`), `tolerance_abs`, `tolerance_rel`, `ecf_policy` (`full_score` \| `zero`), `score_decimals`, `created_at`, `updated_at`. Public task JSON is only `id`, `title`, `text`, `max_score`, `grading_mode`, `share_token`.

The login form maps `401` to «Неверная почта или пароль» and register maps `409` to «Преподаватель с такой почтой уже зарегистрирован». The client also rejects passwords outside 8–128 characters before the request.

`POST /public/tasks/{share_token}/submissions` body: `student_name`, `text`. `202`: `{id, access_token, status: "queued"}`. `GET /public/submissions/{id}?access_token=` returns `{id, status, score, max_score, feedback, criteria}`. `status` is `queued`, `processing`, `done`, `needs_manual_review`, or `failed`. `criteria` is `[{title, score, max_score, status}]` or `null`. Both calls use `auth: false` and `root: true`. The student page stores only `{id, access_token}` in `localStorage` under `taskchecker.submission.<shareToken>` and polls every 2 seconds while the status is `queued` or `processing`.

Rubric JSON is `{task_version, status, rubric, error}` with `status` of `pending`, `ready`, `needs_manual_review`, or `failed`. The task page polls it every 2 seconds while it is `pending`. A teacher submission list item is `{id, student_name, created_at, status, score, max_score}`. `GET /api/submissions/{id}` is `{id, student_name, text, status, created_at, score, max_score, report, feedback, needs_manual_review}`. `report` is the `FinalReport` document (`breakdown`, `final_score`, `feedback`, `needs_manual_review`). The detail view reads `breakdown[].cascade` and, when present, `breakdown[].quote` (or the same checkpoint's `feedback[].quote`) as the evidence span. Teacher grading statuses `queued` and `processing` (and the stored `pending` / `grading` aliases) are polled every 2 seconds. The teacher client is `src/api/grading.ts`; the student client is `src/api/submissions.ts`.

## Routes

| Path | Who | Page |
| --- | --- | --- |
| `/` | anyone | Redirect to `/teacher` or `/login` |
| `/login` | guest | Login, `POST /auth/login` |
| `/register` | guest | Register, `POST /auth/register` |
| `/teacher` | teacher | Task list and a copyable student link `/t/:shareToken` |
| `/teacher/tasks/new` | teacher | Create a task |
| `/teacher/tasks/:id` | teacher | Edit the task, rubric, submissions |
| `/teacher/tasks/:id/submissions/:submissionId` | teacher | Score breakdown, cascade flags, quotes, feedback |
| `/t/:shareToken` | student, no account | Task, solution form, score and feedback |

Teacher routes wait for `GET /me` when a token is already stored, then redirect to `/login`. Guest routes redirect to `/teacher` when the session is valid.
