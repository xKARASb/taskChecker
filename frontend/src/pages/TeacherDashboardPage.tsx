import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listTasks } from "../api/tasks";
import type { Task } from "../api/types";
import { Alert } from "../components/Alert";
import { ButtonLink } from "../components/Button";
import { Card } from "../components/Card";
import { Spinner } from "../components/Spinner";
import { messageFromError } from "./errors";
import { formatAmount, gradingModeLabel } from "./labels";
import { ShareLink } from "./ShareLink";
import styles from "./pages.module.css";

export function TeacherDashboardPage() {
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    document.title = "Задания — taskChecker";
  }, []);

  useEffect(() => {
    let mounted = true;
    listTasks()
      .then((loaded) => {
        if (mounted) setTasks(loaded);
      })
      .catch((reason: unknown) => {
        if (mounted) setError(messageFromError(reason, "Не удалось загрузить задания"));
      });
    return () => {
      mounted = false;
    };
  }, []);

  return (
    <>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.kicker}>Кабинет</p>
          <h1>Задания</h1>
          <p className={styles.lead}>
            Ссылку можно отправить студентам: они откроют её без регистрации.
          </p>
        </div>
        <ButtonLink to="/teacher/tasks/new">Новое задание</ButtonLink>
      </header>

      {error ? <Alert tone="error">{error}</Alert> : null}
      {tasks === null && !error ? <Spinner label="Загружаем задания" /> : null}
      {tasks && tasks.length === 0 ? (
        <Card title="Пока нет заданий">
          <p className={styles.lead}>Создайте первое задание и отправьте ссылку группе.</p>
        </Card>
      ) : null}
      {tasks && tasks.length > 0 ? (
        <div className={styles.stack}>
          {tasks.map((task) => (
            <Card key={task.id}>
              <h2 className={styles.taskTitle}>
                <Link to={`/teacher/tasks/${task.id}`}>{task.title}</Link>
              </h2>
              <p className={styles.meta}>
                {formatAmount(task.max_score, task.score_decimals)} баллов · {gradingModeLabel(task.grading_mode)}
              </p>
              <ShareLink shareToken={task.share_token} />
            </Card>
          ))}
        </div>
      ) : null}
    </>
  );
}
