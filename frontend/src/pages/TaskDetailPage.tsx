import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { approveRubric, getRubric, listSubmissions, rebuildRubric, rubricErrorsFrom, saveRubric } from "../api/grading";
import { ApiError } from "../api/client";
import { getTask, updateTask } from "../api/tasks";
import type { RubricDocument, RubricPathError, RubricState, SubmissionSummary, Task } from "../api/types";
import { Alert } from "../components/Alert";
import { Button, ButtonLink } from "../components/Button";
import { Card } from "../components/Card";
import { Spinner } from "../components/Spinner";
import { messageFromError } from "./errors";
import { formatScore, formatWhen, submissionStatusLabel, waitingForApprovalLabel } from "./labels";
import { POLL_INTERVAL_MS, submissionInProgress } from "./polling";
import { RubricPanel } from "./RubricPanel";
import { ShareLink } from "./ShareLink";
import { TaskFields } from "./TaskFields";
import {
  taskToForm,
  toTaskUpdate,
  validateTaskForm,
  type TaskFieldErrors,
  type TaskFormValues,
} from "./taskFormState";
import { submissionWaitsForApproval } from "./rubricDraft";
import { usePolling } from "./usePolling";
import styles from "./pages.module.css";

export function TaskDetailPage() {
  const { id = "" } = useParams();
  const [task, setTask] = useState<Task | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [values, setValues] = useState<TaskFormValues | null>(null);
  const [fieldErrors, setFieldErrors] = useState<TaskFieldErrors>({});
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [rubric, setRubric] = useState<RubricState | null>(null);
  const [rubricGeneration, setRubricGeneration] = useState(0);
  const [rubricError, setRubricError] = useState<string | null>(null);
  const [rubricFieldErrors, setRubricFieldErrors] = useState<RubricPathError[]>([]);
  const [rubricNotice, setRubricNotice] = useState<string | null>(null);
  const [rebuilding, setRebuilding] = useState(false);
  const [savingRubric, setSavingRubric] = useState(false);
  const [approving, setApproving] = useState(false);
  const [submissions, setSubmissions] = useState<SubmissionSummary[] | null>(null);
  const [submissionsError, setSubmissionsError] = useState<string | null>(null);

  const mounted = useRef(true);
  const rubricSeq = useRef(0);
  const submissionSeq = useRef(0);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    document.title = "Задание — taskChecker";
  }, []);

  const refreshRubric = useCallback(async () => {
    const seq = ++rubricSeq.current;
    try {
      const next = await getRubric(id);
      if (!mounted.current || seq !== rubricSeq.current) return;
      setRubric(next);
      setRubricError(null);
    } catch (reason) {
      if (!mounted.current || seq !== rubricSeq.current) return;
      setRubricError(messageFromError(reason, "Не удалось загрузить критерии"));
    }
  }, [id]);

  const refreshSubmissions = useCallback(async () => {
    const seq = ++submissionSeq.current;
    try {
      const next = await listSubmissions(id);
      if (!mounted.current || seq !== submissionSeq.current) return;
      setSubmissions(next);
      setSubmissionsError(null);
    } catch (reason) {
      if (!mounted.current || seq !== submissionSeq.current) return;
      setSubmissionsError(messageFromError(reason, "Не удалось загрузить работы"));
    }
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    setTask(null);
    setValues(null);
    setLoadError(null);
    setRubric(null);
    setSubmissions(null);
    setRubricError(null);
    setSubmissionsError(null);
    getTask(id)
      .then((loaded) => {
        if (cancelled) return;
        setTask(loaded);
        setValues(taskToForm(loaded));
        document.title = `${loaded.title} — taskChecker`;
      })
      .catch((reason: unknown) => {
        if (!cancelled) setLoadError(messageFromError(reason, "Задание не найдено"));
      });
    void refreshRubric();
    void refreshSubmissions();
    return () => {
      cancelled = true;
    };
  }, [id, refreshRubric, refreshSubmissions]);

  usePolling(rubric?.status === "pending", POLL_INTERVAL_MS, () => {
    void refreshRubric();
  });

  const rubricApproved = rubric ? rubric.approved === true : null;
  // A draft rubric keeps new work queued. Poll so a submission that arrives
  // while this page is open shows up as waiting for approval.
  const submissionsActive =
    rubricApproved === false || (submissions?.some((item) => submissionInProgress(item.status)) ?? false);
  usePolling(submissionsActive, POLL_INTERVAL_MS, () => {
    void refreshSubmissions();
  });

  function onChange(patch: Partial<TaskFormValues>) {
    setValues((current) => (current ? { ...current, ...patch } : current));
    setSaved(null);
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!values || !task) return;
    const next = validateTaskForm(values);
    setFieldErrors(next);
    if (Object.keys(next).length > 0) return;
    setSaving(true);
    setSaveError(null);
    setSaved(null);
    try {
      const updated = await updateTask(task.id, toTaskUpdate(values));
      if (!mounted.current) return;
      const versionChanged = updated.version !== task.version;
      setTask(updated);
      setValues(taskToForm(updated));
      setSaved(versionChanged ? "Сохранено. Критерии пересобираются." : "Сохранено.");
      if (versionChanged) void refreshRubric();
    } catch (reason) {
      if (mounted.current) setSaveError(messageFromError(reason, "Не удалось сохранить задание"));
    } finally {
      if (mounted.current) setSaving(false);
    }
  }

  async function onRebuild() {
    setRebuilding(true);
    setRubricError(null);
    try {
      const next = await rebuildRubric(id);
      if (!mounted.current) return;
      rubricSeq.current += 1;
      setRubric(next);
      setRubricGeneration((generation) => generation + 1);
      setRubricFieldErrors([]);
      setRubricNotice(null);
    } catch (reason) {
      if (mounted.current) setRubricError(messageFromError(reason, "Не удалось пересобрать критерии"));
    } finally {
      if (mounted.current) setRebuilding(false);
    }
  }

  function onRubricEdit() {
    setRubricFieldErrors([]);
    setRubricNotice(null);
    setRubricError(null);
  }

  async function onSaveRubric(document: RubricDocument): Promise<boolean> {
    setSavingRubric(true);
    setRubricError(null);
    setRubricNotice(null);
    setRubricFieldErrors([]);
    try {
      const next = await saveRubric(id, document);
      if (!mounted.current) return false;
      rubricSeq.current += 1;
      setRubric(next);
      setRubricGeneration((generation) => generation + 1);
      setRubricNotice(
        next.approved
          ? "Критерии сохранены."
          : "Критерии сохранены как черновик. Подтвердите их, чтобы проверить работы.",
      );
      return true;
    } catch (reason) {
      if (!mounted.current) return false;
      const fields = rubricErrorsFrom(reason);
      if (fields.length > 0) {
        setRubricFieldErrors(fields);
        setRubricError("Сервер не принял критерии. Исправьте отмеченные поля.");
      } else {
        setRubricError(messageFromError(reason, "Не удалось сохранить критерии"));
      }
      return false;
    } finally {
      if (mounted.current) setSavingRubric(false);
    }
  }

  async function onApproveRubric(): Promise<boolean> {
    setApproving(true);
    setRubricError(null);
    setRubricNotice(null);
    try {
      const next = await approveRubric(id);
      if (!mounted.current) return false;
      rubricSeq.current += 1;
      setRubric(next);
      setRubricGeneration((generation) => generation + 1);
      setRubricFieldErrors([]);
      setRubricNotice("Критерии подтверждены. Проверка работ запущена.");
      void refreshSubmissions();
      return true;
    } catch (reason) {
      if (!mounted.current) return false;
      if (reason instanceof ApiError && reason.status === 409) {
        setRubricError("Подтвердить можно только готовые критерии.");
      } else {
        setRubricError(messageFromError(reason, "Не удалось подтвердить критерии"));
      }
      return false;
    } finally {
      if (mounted.current) setApproving(false);
    }
  }

  if (loadError) {
    return (
      <>
        <Alert tone="error">{loadError}</Alert>
        <p className={styles.switch}>
          <Link to="/teacher">К списку заданий</Link>
        </p>
      </>
    );
  }

  if (!task || !values) return <Spinner label="Загружаем задание" />;

  const waitingCount = (submissions ?? []).filter((item) => submissionWaitsForApproval(item, rubricApproved)).length;

  return (
    <>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.kicker}>Кабинет</p>
          <h1>{task.title}</h1>
          <p className={styles.lead}>
            Версия {task.version}. Эталон виден только вам.
          </p>
        </div>
        <ButtonLink to="/teacher" variant="secondary">
          Все задания
        </ButtonLink>
      </header>
      <div className={styles.stack}>
        <Card title="Ссылка для студентов">
          <ShareLink shareToken={task.share_token} label="Адрес" />
        </Card>
        <Card title="Редактор">
          <form className={styles.stack} onSubmit={onSubmit} noValidate>
            {saveError ? <Alert tone="error">{saveError}</Alert> : null}
            {saved ? <Alert tone="success">{saved}</Alert> : null}
            <TaskFields values={values} errors={fieldErrors} disabled={saving} onChange={onChange} />
            <div>
              <Button type="submit" loading={saving}>
                Сохранить
              </Button>
            </div>
          </form>
        </Card>
        <div className={styles.stack} data-testid="rubric-approval">
        {waitingCount > 0 ? <Alert tone="info">{waitingForApprovalLabel(waitingCount)}</Alert> : null}
        <RubricPanel
          rubric={rubric}
          taskMaxScore={task.max_score}
          error={rubricError}
          fieldErrors={rubricFieldErrors}
          notice={rubricNotice}
          rebuilding={rebuilding}
          saving={savingRubric}
          approving={approving}
          generation={rubricGeneration}
          onRebuild={() => void onRebuild()}
          onSave={onSaveRubric}
          onApprove={onApproveRubric}
          onEdit={onRubricEdit}
        />
        </div>
        <Card title="Работы">
          {submissionsError ? <Alert tone="error">{submissionsError}</Alert> : null}
          {submissions === null && !submissionsError ? <Spinner label="Загружаем работы" /> : null}
          {submissions && submissions.length === 0 ? <p className={styles.lead}>Пока нет работ.</p> : null}
          {submissions && submissions.length > 0 ? (
            <div className={styles.tableWrap}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th>Студент</th>
                    <th>Статус</th>
                    <th>Балл</th>
                    <th>Сдано</th>
                  </tr>
                </thead>
                <tbody>
                  {submissions.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <Link to={`/teacher/tasks/${task.id}/submissions/${item.id}`}>{item.student_name}</Link>
                      </td>
                      <td>{submissionStatusLabel(item.status, submissionWaitsForApproval(item, rubricApproved))}</td>
                      <td>{formatScore(item.score, item.max_score, task.score_decimals)}</td>
                      <td>{formatWhen(item.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </Card>
      </div>
    </>
  );
}
