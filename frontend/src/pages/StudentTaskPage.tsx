import { useEffect, useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import {
  createSubmission,
  getSubmission,
  isPendingSubmission,
  SUBMISSION_POLL_MS,
  type SubmissionView,
} from "../api/submissions";
import { getPublicTask } from "../api/tasks";
import type { PublicTask } from "../api/types";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Input } from "../components/Input";
import { FullPageSpinner, Spinner } from "../components/Spinner";
import { Textarea } from "../components/Textarea";
import styles from "./pages.module.css";
import {
  clearSubmissionReceipt,
  readSubmissionReceipt,
  writeSubmissionReceipt,
  type SubmissionReceipt,
} from "./studentSubmissionStorage";

const SOLUTION_HINT =
  "Запишите ход решения: формулы, подстановки и единицы измерения (например, MC = 10 руб./шт., эластичность −1,5).";

const CRITERION_STATUS: Record<string, string> = {
  correct: "верно",
  incorrect: "ошибка",
  partial: "частично",
  methodologically_correct: "метод верный",
  skipped: "пропущен",
  needs_manual_review: "ручная проверка",
};

type TaskPhase =
  | { kind: "loading" }
  | { kind: "ready"; task: PublicTask }
  | { kind: "missing" }
  | { kind: "error"; message: string };

type FieldErrors = {
  studentName?: string;
  text?: string;
};

export function StudentTaskPage() {
  const { shareToken } = useParams();
  if (!shareToken) {
    return (
      <Card title="Ссылка неполная">
        <p className={styles.lead}>В адресе нет задания. Проверьте ссылку от преподавателя.</p>
      </Card>
    );
  }
  return <StudentTask key={shareToken} shareToken={shareToken} />;
}

function StudentTask({ shareToken }: { shareToken: string }) {
  const [phase, setPhase] = useState<TaskPhase>({ kind: "loading" });
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [receipt, setReceipt] = useState<SubmissionReceipt | null>(() => readSubmissionReceipt(shareToken));
  const [pollAttempt, setPollAttempt] = useState(0);
  const [view, setView] = useState<SubmissionView | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [studentName, setStudentName] = useState("");
  const [text, setText] = useState("");
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setPhase({ kind: "loading" });
    document.title = "Задание — taskChecker";
    getPublicTask(shareToken, controller.signal)
      .then((task) => {
        if (controller.signal.aborted) return;
        document.title = `${task.title} — taskChecker`;
        setPhase({ kind: "ready", task });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 404) {
          document.title = "Задание не найдено — taskChecker";
          setPhase({ kind: "missing" });
          return;
        }
        setPhase({
          kind: "error",
          message: error instanceof ApiError && error.status === 0 ? error.detail : "Не удалось загрузить задание",
        });
      });
    return () => controller.abort();
  }, [shareToken, loadAttempt]);

  useEffect(() => {
    if (!receipt) return;
    const controller = new AbortController();
    let timer = 0;

    const poll = () => {
      getSubmission(receipt.id, receipt.access_token, controller.signal)
        .then((next) => {
          if (controller.signal.aborted) return;
          setView(next);
          setPollError(null);
          if (isPendingSubmission(next.status)) {
            timer = window.setTimeout(poll, SUBMISSION_POLL_MS);
          }
        })
        .catch((error: unknown) => {
          if (controller.signal.aborted) return;
          if (error instanceof ApiError && (error.status === 404 || error.status === 401 || error.status === 403)) {
            clearSubmissionReceipt(shareToken);
            setReceipt(null);
            setView(null);
            setPollError("Сохранённый результат больше недоступен. Отправьте решение ещё раз.");
            return;
          }
          setPollError(
            error instanceof ApiError && error.status === 0 ? error.detail : "Не удалось узнать статус проверки.",
          );
        });
    };

    poll();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [receipt, pollAttempt, shareToken]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (phase.kind !== "ready") return;
    const nextErrors: FieldErrors = {};
    if (!studentName.trim()) nextErrors.studentName = "Введите имя";
    if (!text.trim()) nextErrors.text = "Введите решение";
    setFieldErrors(nextErrors);
    if (nextErrors.studentName || nextErrors.text) return;

    setSubmitting(true);
    setFormError(null);
    try {
      const created = await createSubmission(shareToken, {
        student_name: studentName.trim(),
        text,
      });
      const nextReceipt = { id: created.id, access_token: created.access_token };
      writeSubmissionReceipt(shareToken, nextReceipt);
      setPollError(null);
      setView({
        id: created.id,
        status: "queued",
        score: null,
        max_score: phase.task.max_score,
        feedback: null,
        criteria: null,
      });
      setReceipt(nextReceipt);
    } catch (error: unknown) {
      setFormError(messageForSubmitError(error));
    } finally {
      setSubmitting(false);
    }
  }

  const task = phase.kind === "ready" ? phase.task : null;

  return (
    <>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.kicker}>Студент</p>
          <h1>{task ? task.title : "Решение задачи"}</h1>
          <p className={styles.lead}>Регистрация не нужна. Достаточно имени и текста решения.</p>
        </div>
      </header>

      {phase.kind === "loading" ? <FullPageSpinner label="Загружаем задание" /> : null}

      {phase.kind === "missing" ? (
        <Card title="Задание не найдено">
          <p className={styles.lead}>По этой ссылке задания нет. Попросите преподавателя прислать её ещё раз.</p>
        </Card>
      ) : null}

      {phase.kind === "error" ? (
        <Card title="Не удалось открыть задание">
          <div className={styles.stack}>
            <Alert tone="error">{phase.message}</Alert>
            <div>
              <Button variant="secondary" onClick={() => setLoadAttempt((attempt) => attempt + 1)}>
                Повторить
              </Button>
            </div>
          </div>
        </Card>
      ) : null}

      {task ? (
        <div className={styles.stack}>
          <Card title="Условие">
            <p className={styles.taskText}>{task.text}</p>
            <p className={styles.meta}>Максимальный балл: {formatPoints(task.max_score)}</p>
          </Card>

          {receipt || view || pollError ? (
            <SubmissionResult
              view={view}
              pollError={pollError}
              onRetry={receipt ? () => setPollAttempt((attempt) => attempt + 1) : undefined}
            />
          ) : null}

          <Card title="Ваше решение">
            <form className={styles.stack} onSubmit={onSubmit} noValidate aria-label="Отправка решения">
              {formError ? <Alert tone="error">{formError}</Alert> : null}
              <Input
                label="Ваше имя"
                name="student_name"
                autoComplete="name"
                value={studentName}
                error={fieldErrors.studentName}
                placeholder="Анна Иванова"
                onChange={(event) => setStudentName(event.target.value)}
              />
              <Textarea
                label="Решение"
                name="text"
                className={styles.solution}
                rows={14}
                value={text}
                error={fieldErrors.text}
                hint={SOLUTION_HINT}
                placeholder="Ход решения, формулы и ответ"
                onChange={(event) => setText(event.target.value)}
              />
              <div className={styles.actions}>
                <Button type="submit" loading={submitting}>
                  {receipt ? "Отправить заново" : "Отправить"}
                </Button>
              </div>
              {receipt ? (
                <p className={styles.meta}>Новое решение отправится отдельно и заменит результат на этой странице.</p>
              ) : null}
            </form>
          </Card>
        </div>
      ) : null}
    </>
  );
}

function SubmissionResult({
  view,
  pollError,
  onRetry,
}: {
  view: SubmissionView | null;
  pollError: string | null;
  onRetry?: () => void;
}) {
  const pending = view ? isPendingSubmission(view.status) : false;
  const waitingForRubric = view?.waiting_for_rubric === true && view.status === "queued";
  const feedback = view?.feedback?.trim() ?? "";

  return (
    <Card title="Результат">
      <div className={styles.stack} aria-live="polite">
        {!view && !pollError ? <Spinner label="Загружаем результат" /> : null}
        {pollError ? <Alert tone="error">{pollError}</Alert> : null}
        {waitingForRubric ? <Alert tone="info">Работа принята, ожидает проверки</Alert> : null}
        {view?.status === "needs_manual_review" ? (
          <Alert tone="info">
            Решение отправлено на ручную проверку. Преподаватель посмотрит его и поставит балл.
          </Alert>
        ) : null}
        {view?.status === "failed" ? (
          <Alert tone="error">
            Не удалось проверить решение. Отправьте его ещё раз — проверка начнётся заново.
          </Alert>
        ) : null}
        {view?.status === "done" ? <p className={styles.kicker}>Проверено</p> : null}
        {pending && !waitingForRubric ? (
          <Spinner
            label={view?.status === "processing" ? "Проверяем решение…" : "Решение в очереди на проверку"}
          />
        ) : null}
        {view && !pending && view.score !== null ? (
          <p className={styles.scoreLine}>
            <span className={styles.scoreValue}>{formatPoints(view.score)}</span>
            <span className={styles.scoreOf}> из {formatPoints(view.max_score)}</span>
          </p>
        ) : null}
        {view?.criteria && view.criteria.length > 0 ? (
          <ul className={styles.criteria}>
            {view.criteria.map((item, index) => (
              <li key={`${item.title}-${index}`} className={styles.criterion}>
                <span>{item.title}</span>
                <span className={styles.criterionScore}>
                  {formatPoints(item.score)} / {formatPoints(item.max_score)}
                </span>
                <span className={styles.criterionStatus}>{criterionStatusLabel(item.status)}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {feedback ? <p className={styles.feedback}>{feedback}</p> : null}
        {pollError && onRetry ? (
          <div>
            <Button variant="secondary" onClick={onRetry}>
              Проверить статус ещё раз
            </Button>
          </div>
        ) : null}
      </div>
    </Card>
  );
}

function criterionStatusLabel(status: string): string {
  return CRITERION_STATUS[status] ?? status;
}

export function formatPoints(value: number): string {
  if (!Number.isFinite(value)) return "—";
  const negative = value < 0;
  const rounded = Math.round(Math.abs(value) * 100) / 100;
  const [whole, frac] = rounded.toFixed(2).split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  const digits = frac === "00" ? grouped : frac.endsWith("0") ? `${grouped},${frac[0]}` : `${grouped},${frac}`;
  return negative ? `−${digits}` : digits;
}

function messageForSubmitError(error: unknown): string {
  if (!(error instanceof ApiError)) return "Не удалось отправить решение. Попробуйте ещё раз.";
  if (error.status === 0) return error.detail;
  if (error.status === 404) return "Задание по этой ссылке не найдено";
  if (error.status === 422) return "Проверьте имя и текст решения";
  return "Не удалось отправить решение. Попробуйте ещё раз.";
}
