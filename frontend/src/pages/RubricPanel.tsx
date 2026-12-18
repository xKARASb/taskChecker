import type { RubricDocument, RubricPathError, RubricState } from "../api/types";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Spinner } from "../components/Spinner";
import { rubricStatusLabel } from "./labels";
import { RubricEditor } from "./RubricEditor";
import styles from "./pages.module.css";

type RubricPanelProps = {
  rubric: RubricState | null;
  taskMaxScore: number;
  error: string | null;
  fieldErrors: RubricPathError[];
  notice: string | null;
  rebuilding: boolean;
  saving: boolean;
  approving: boolean;
  generation: number;
  onRebuild: () => void;
  onSave: (rubric: RubricDocument) => Promise<boolean>;
  onApprove: () => Promise<boolean>;
  onEdit: () => void;
};

export function RubricPanel({
  rubric,
  taskMaxScore,
  error,
  fieldErrors,
  notice,
  rebuilding,
  saving,
  approving,
  generation,
  onRebuild,
  onSave,
  onApprove,
  onEdit,
}: RubricPanelProps) {
  const pending = rubric?.status === "pending";
  const document = rubric?.rubric ?? null;
  const editable = rubric !== null && document !== null && !pending;
  const approved = rubric?.approved === true;

  return (
    <Card
      title={
        <span className={styles.titleRow}>
          Критерии
          {rubric ? <span className={statusClass(rubric.status)}>{rubricStatusLabel(rubric.status)}</span> : null}
          {editable ? (
            <span className={approved ? styles.badgeOk : styles.badgeWarn}>{approved ? "Подтверждён" : "Черновик"}</span>
          ) : null}
        </span>
      }
    >
      <div className={styles.stack}>
        {rubric === null && !error ? <Spinner label="Загружаем критерии" /> : null}
        {error ? <Alert tone="error">{error}</Alert> : null}
        {notice ? <Alert tone="success">{notice}</Alert> : null}
        {rubric?.error ? <Alert tone={rubric.status === "failed" ? "error" : "info"}>{rubric.error}</Alert> : null}
        {rubric ? (
          <p className={styles.meta}>
            Версия задания {rubric.task_version}
            {rubric.rubric_revision !== undefined ? ` · редакция ${rubric.rubric_revision}` : ""}
          </p>
        ) : null}
        {pending ? <Spinner label="Критерии собираются" /> : null}
        {editable && document ? (
          <RubricEditor
            key={`${generation}:${rubric.task_version}:${rubric.rubric_revision ?? 0}:${rubric.status}:${rubric.approved}:${rubric.edited}`}
            rubric={document}
            taskMaxScore={taskMaxScore}
            approved={approved}
            approvedAt={rubric.approved_at ?? null}
            status={rubric.status}
            serverErrors={fieldErrors}
            saving={saving}
            approving={approving}
            onSave={onSave}
            onApprove={onApprove}
            onEdit={onEdit}
          />
        ) : null}
        {!pending && rubric && !document && rubric.status !== "failed" ? (
          <p className={styles.lead}>Критерии ещё не готовы.</p>
        ) : null}
        <div className={styles.rebuild}>
          <Button type="button" variant="secondary" loading={rebuilding} onClick={onRebuild}>
            Пересобрать критерии
          </Button>
        </div>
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
