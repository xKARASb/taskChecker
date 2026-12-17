import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { createTask } from "../api/tasks";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { messageFromError } from "./errors";
import { TaskFields } from "./TaskFields";
import { emptyTaskForm, toTaskBody, validateTaskForm, type TaskFieldErrors, type TaskFormValues } from "./taskFormState";
import styles from "./pages.module.css";

export function NewTaskPage() {
  const navigate = useNavigate();
  const [values, setValues] = useState<TaskFormValues>(emptyTaskForm);
  const [errors, setErrors] = useState<TaskFieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    document.title = "Новое задание — taskChecker";
  }, []);

  function onChange(patch: Partial<TaskFormValues>) {
    setValues((current) => ({ ...current, ...patch }));
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const next = validateTaskForm(values);
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setPending(true);
    setFormError(null);
    try {
      const created = await createTask(toTaskBody(values));
      navigate(`/teacher/tasks/${created.id}`, { replace: true });
    } catch (reason) {
      setFormError(messageFromError(reason, "Не удалось сохранить задание"));
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.kicker}>Кабинет</p>
          <h1>Новое задание</h1>
          <p className={styles.lead}>Условие, эталон и правила проверки. Критерии соберутся после сохранения.</p>
        </div>
      </header>
      <Card>
        <form className={styles.stack} onSubmit={onSubmit} noValidate>
          {formError ? <Alert tone="error">{formError}</Alert> : null}
          <TaskFields values={values} errors={errors} disabled={pending} onChange={onChange} />
          <div>
            <Button type="submit" loading={pending}>
              Сохранить
            </Button>
          </div>
          <p className={styles.switch}>
            <Link to="/teacher">К списку заданий</Link>
          </p>
        </form>
      </Card>
    </>
  );
}
