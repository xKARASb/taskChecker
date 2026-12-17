import { useEffect } from "react";
import { Link } from "react-router-dom";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Input } from "../components/Input";
import { Textarea } from "../components/Textarea";
import styles from "./pages.module.css";

export function NewTaskPage() {
  useEffect(() => {
    document.title = "Новое задание — taskChecker";
  }, []);

  return (
    <>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.kicker}>Кабинет</p>
          <h1>Новое задание</h1>
          <p className={styles.lead}>
            Условие, эталон и балл. Сохранение подключим к API заданий.
          </p>
        </div>
      </header>
      <Card>
        <form className={styles.stack}>
          <Alert tone="info">Форма пока не отправляется на сервер.</Alert>
          <Input label="Название" name="title" disabled placeholder="Издержки фирмы" />
          <Textarea label="Условие" name="text" disabled placeholder="Текст задачи" />
          <Textarea label="Эталонное решение" name="reference_solution" disabled />
          <Input label="Максимальный балл" name="max_score" type="number" disabled defaultValue={10} />
          <Textarea
            label="Методические указания"
            name="guidelines"
            hint="Необязательно"
            disabled
          />
          <div>
            <Button type="button" disabled>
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
