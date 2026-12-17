import { useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { Alert } from "../components/Alert";
import { Card } from "../components/Card";
import styles from "./pages.module.css";

export function TaskDetailPage() {
  const { id } = useParams();

  useEffect(() => {
    document.title = "Задание — taskChecker";
  }, []);

  return (
    <>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.kicker}>Кабинет</p>
          <h1>Задание</h1>
          <p className={styles.lead}>
            Карточка, ссылка для студентов и список работ появятся здесь.
          </p>
        </div>
      </header>
      <Card title="Черновик страницы">
        <Alert tone="info">Данные задания ещё не загружаются.</Alert>
        <p>
          Идентификатор: <code className={styles.token}>{id}</code>
        </p>
        <p className={styles.switch}>
          <Link to="/teacher">К списку заданий</Link>
        </p>
      </Card>
    </>
  );
}
