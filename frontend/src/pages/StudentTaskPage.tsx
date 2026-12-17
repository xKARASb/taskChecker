import { useEffect } from "react";
import { useParams } from "react-router-dom";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Input } from "../components/Input";
import { Textarea } from "../components/Textarea";
import styles from "./pages.module.css";

export function StudentTaskPage() {
  const { shareToken } = useParams();

  useEffect(() => {
    document.title = "Задание — taskChecker";
  }, []);

  return (
    <>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.kicker}>Студент</p>
          <h1>Решение задачи</h1>
          <p className={styles.lead}>Регистрация не нужна. Достаточно имени и текста решения.</p>
        </div>
      </header>
      <Card>
        <form className={styles.stack}>
          <Alert tone="info">Отправка решения появится вместе с API сдачи.</Alert>
          <p>
            Ссылка задания: <code className={styles.token}>{shareToken}</code>
          </p>
          <Input label="Ваше имя" name="student_name" disabled placeholder="Анна Иванова" />
          <Textarea label="Решение" name="text" disabled placeholder="Ход решения и ответ" />
          <div>
            <Button type="button" disabled>
              Отправить
            </Button>
          </div>
        </form>
      </Card>
    </>
  );
}
