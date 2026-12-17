import { useEffect } from "react";
import { ButtonLink } from "../components/Button";
import { Card } from "../components/Card";
import styles from "./pages.module.css";

export function TeacherDashboardPage() {
  useEffect(() => {
    document.title = "Задания — taskChecker";
  }, []);

  return (
    <>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.kicker}>Кабинет</p>
          <h1>Задания</h1>
          <p className={styles.lead}>
            Здесь будет список ваших задач и ссылки, которые можно отправить студентам.
          </p>
        </div>
        <ButtonLink to="/teacher/tasks/new">Новое задание</ButtonLink>
      </header>
      <Card title="Пока пусто">
        <p className={styles.lead}>Когда появится API заданий, карточки задач встанут на это место.</p>
      </Card>
    </>
  );
}
