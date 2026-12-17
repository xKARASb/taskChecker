import type { RubricState } from "../api/types";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Spinner } from "../components/Spinner";
import { checkpointTypeLabel, formatAmount, rubricStatusLabel } from "./labels";
import styles from "./pages.module.css";

type RubricPanelProps = {
  rubric: RubricState | null;
  error: string | null;
  rebuilding: boolean;
  onRebuild: () => void;
};

export function RubricPanel({ rubric, error, rebuilding, onRebuild }: RubricPanelProps) {
  const pending = rubric?.status === "pending";
  const checkpoints = rubric?.rubric?.checkpoints ?? [];

  return (
    <Card
      title={
        <span className={styles.titleRow}>
          Критерии
          {rubric ? (
            <span className={statusClass(rubric.status)} aria-live="polite">
              {rubricStatusLabel(rubric.status)}
            </span>
          ) : null}
        </span>
      }
    >
      {rubric === null && !error ? <Spinner label="Загружаем критерии" /> : null}
      {error ? <Alert tone="error">{error}</Alert> : null}
      {rubric?.error ? <Alert tone={rubric.status === "failed" ? "error" : "info"}>{rubric.error}</Alert> : null}
      {rubric ? (
        <p className={styles.meta}>Версия задания {rubric.task_version}</p>
      ) : null}
      {pending ? <Spinner label="Критерии собираются" /> : null}
      {checkpoints.length > 0 ? (
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th>Шаг</th>
                <th>Тип</th>
                <th>Макс. балл</th>
                <th>Зависит от</th>
              </tr>
            </thead>
            <tbody>
              {checkpoints.map((checkpoint) => (
                <tr key={checkpoint.id}>
                  <td>
                    {checkpoint.title}{" "}
                    <span className={styles.token}>{checkpoint.id}</span>
                  </td>
                  <td>{checkpointTypeLabel(checkpoint.type)}</td>
                  <td>{formatAmount(checkpoint.max_score)}</td>
                  <td>{checkpoint.depends_on.length > 0 ? checkpoint.depends_on.join(", ") : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {!pending && rubric && checkpoints.length === 0 && rubric.status !== "failed" ? (
        <p className={styles.lead}>Критерии ещё не готовы.</p>
      ) : null}
      <div className={styles.rebuild}>
        <Button type="button" variant="secondary" loading={rebuilding} onClick={onRebuild}>
          Пересобрать критерии
        </Button>
      </div>
    </Card>
  );
}

function statusClass(status: string): string {
  if (status === "ready") return styles.badgeOk;
  if (status === "failed") return styles.badgeWarn;
  if (status === "needs_manual_review") return styles.badgeWarn;
  return styles.badge;
}
