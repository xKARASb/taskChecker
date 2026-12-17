import { useEffect } from "react";
import { Link } from "react-router-dom";
import { Card } from "../components/Card";
import styles from "./pages.module.css";

export function NotFoundPage() {
  useEffect(() => {
    document.title = "Страница не найдена — taskChecker";
  }, []);

  return (
    <Card title="Страница не найдена">
      <p className={styles.lead}>Такого адреса нет. Проверьте ссылку или вернитесь ко входу.</p>
      <p className={styles.switch}>
        <Link to="/">На главную</Link>
      </p>
    </Card>
  );
}
