# taskChecker

Преподаватель публикует задачу по экономике и получает ссылку. Студент открывает её без регистрации, указывает имя и отправляет решение. Проверка не сводится к одному промпту: число и формула считаются в Python, а экономический смысл и отзыв пишет GigaChat. Контракты стадий и JSON — в [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Четыре стадии

1. **Рубрика.** При создании или изменении задания сильная модель собирает критерии (`checkpoints`: число, формула, экономическая логика или смешанный шаг) и сохраняет их. Для каждой сдачи рубрика не строится заново.
2. **Нормализация.** Быстрая модель достаёт из текста студента числа, единицы, формулы и цитаты. Текст студента ненадёжен и изолирован.
3. **Проверка.** 3A сравнивает числа и формулы в Python, с допуском и переносом ошибки. 3B оценивает экономическую логику только по цитате из работы.
4. **Арбитр.** Сводит баллы и пишет отзыв на русском. В режиме практики эталон студенту не показывается.

## Быстрый старт

```bash
cp .env.example .env
docker compose up --build
```

- Интерфейс: http://localhost:5173
- API: http://localhost:8000/health
- Postgres: localhost:5432, пользователь и база `taskchecker`, пароль `taskchecker`

При старте контейнер API выполняет `alembic upgrade head`, затем поднимает uvicorn. Образ фронтенда — nginx: он отдаёт собранный Vite и проксирует `/api`, `/public` и `/health` на backend, поэтому браузеру не нужен отдельный CORS для этого адреса.

Ключ авторизации GigaChat кладётся в `GIGACHAT_CREDENTIALS`. Если переменная пустая, `create_llm_provider()` берёт `MockLLMProvider` и в сеть не ходит. Так устроены тесты и CI.

## Переменные окружения

Их список и значения по умолчанию — в [.env.example](.env.example). Docker Compose подставляет их в сервис backend. Внутри Compose `DATABASE_URL` указывает на хост `postgres`, а не на `localhost`.

| Переменная | Зачем |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy. В Compose — Postgres, в тестах — SQLite. |
| `GIGACHAT_CREDENTIALS` | Ключ авторизации. Пустой в CI. В логи не пишется. |
| `GIGACHAT_SCOPE` | Область OAuth, по умолчанию `GIGACHAT_API_PERS`. |
| `GIGACHAT_MODEL_FAST` | Нормализация. По умолчанию `GigaChat-2`. |
| `GIGACHAT_MODEL_STRONG` | Рубрика, логика, арбитр. По умолчанию `GigaChat-2-Pro`. |
| `GIGACHAT_AUTH_URL` | Выдача токена. |
| `GIGACHAT_BASE_URL` | Chat API. |
| `GIGACHAT_SSL_VERIFY` | Проверка TLS, см. ниже. |
| `CORS_ORIGINS` | Адреса браузера через запятую, если UI открыт не через nginx этого Compose. |
| `JWT_SECRET`, `JWT_ALGORITHM`, `JWT_TTL_SECONDS` | Токен преподавателя. Секрет по умолчанию только для локального запуска. |

Фронтенд ходит на относительный `/api`. `VITE_API_BASE_URL` нужен, только если API на другом origin: см. [frontend/.env.example](frontend/.env.example).

## GigaChat и российский корневой сертификат

Сертификат GigaChat выпущен российским удостоверяющим центром (НУЦ Минцифры) и не входит в обычный набор доверенных корней. В репозитории лежит этот корень: `backend/app/certs/russian-trusted-root-ca.pem`, источник [gu-st.ru](https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt).

`GIGACHAT_SSL_VERIFY` по умолчанию указывает на этот файл. Значение `true` добавляет его к стандартному хранилищу, `false` отключает проверку. Образ backend также кладёт тот же файл в системное хранилище CA. Клиент httpx читает путь из настройки, а не только системное хранилище.

Живая проверка экономических фикстур, когда ключ задан:

```bash
cd backend
python scripts/live_eval.py
```

Без `GIGACHAT_CREDENTIALS` скрипт ничего не вызывает и завершается с кодом 0. Pytest его не запускает. Ключ скрипт не печатает.

## Тесты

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

## Структура

```
backend/app/
  main.py                 приложение, CORS
  config.py               настройки из окружения
  api/                    auth, задания, рубрика, сдачи, фоновые задачи
  auth/                   пароль Argon2id и JWT
  db/                     модели, сессии, кэш рубрики и проверки
  llm/                    протокол провайдера, GigaChat и mock
  grading/                четыре стадии и run_pipeline
  certs/                  корневой сертификат НУЦ Минцифры
backend/alembic/          миграции, применяются при старте контейнера
backend/tests/            pytest, SQLite
backend/scripts/live_eval.py
frontend/                 Vite, React, TypeScript, русский интерфейс
docs/ARCHITECTURE.md      контракт стадий и API
```

Маршруты преподавателя: `/login`, `/register`, `/teacher`, `/teacher/tasks/new`, `/teacher/tasks/:id`, страница работы. Студент открывает `/t/:shareToken`.
