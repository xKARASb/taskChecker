import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getSubmission, regradeSubmission } from "../api/grading";
import type { CriterionBreakdown, FinalReport, SubmissionDetail } from "../api/types";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Spinner } from "../components/Spinner";
import { messageFromError } from "./errors";
import { errorKindLabel, formatScore, formatWhen, stepStatusLabel, submissionStatusLabel } from "./labels";
import { POLL_INTERVAL_MS, submissionInProgress } from "./polling";
import { usePolling } from "./usePolling";
import styles from "./pages.module.css";

export function SubmissionPage() {
  const { id: taskId = "", submissionId = "" } = useParams();
  const [submission, setSubmission] = useState<SubmissionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [regrading, setRegrading] = useState(false);
  const [regradeError, setRegradeError] = useState<string | null>(null);
  const mounted = useRef(true);
  const seq = useRef(0);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    const ticket = ++seq.current;
    try {
      const next = await getSubmission(submissionId);
      if (!mounted.current || ticket !== seq.current) return;
      setSubmission(next);
      setError(null);
      document.title = `${next.student_name} — работа — taskChecker`;
    } catch (reason) {
      if (!mounted.current || ticket !== seq.current) return;
      setError(messageFromError(reason, "Работа не найдена"));
    }
  }, [submissionId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  usePolling(submission ? submissionInProgress(submission.status) : false, POLL_INTERVAL_MS, () => {
    void refresh();
  });

  async function onRegrade() {
    setRegrading(true);
    setRegradeError(null);
    try {
      await regradeSubmission(submissionId);
      if (!mounted.current) return;
      setSubmission((current) =>
        current ? { ...current, status: "queued", score: null, report: null, feedback: null } : current,
      );
      await refresh();
    } catch (reason) {
      if (mounted.current) setRegradeError(messageFromError(reason, "Не удалось запустить перепроверку"));
    } finally {
      if (mounted.current) setRegrading(false);
    }
  }

  if (error) {
    return (
      <>
        <Alert tone="error">{error}</Alert>
        <p className={styles.switch}>
          <Link to={`/teacher/tasks/${taskId}`}>К заданию</Link>
        </p>
      </>
    );
  }

  if (!submission) return <Spinner label="Загружаем работу" />;

  const manual = submission.needs_manual_review || submission.report?.needs_manual_review === true;
  const report = submission.report;

  return (
    <>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.kicker}>Работа</p>
          <div className={styles.titleRow}>
            <h1>{submission.student_name}</h1>
            {manual ? <span className={styles.badgeWarn}>Нужна ручная проверка</span> : null}
          </div>
          <p className={styles.lead}>
            {submissionStatusLabel(submission.status)} · {formatScore(submission.score, submission.max_score)} ·{" "}
            {formatWhen(submission.created_at)}
          </p>
        </div>
        <Button type="button" variant="secondary" loading={regrading} onClick={() => void onRegrade()}>
          Перепроверить
        </Button>
      </header>
      <div className={styles.stack}>
        {regradeError ? <Alert tone="error">{regradeError}</Alert> : null}
        {submissionInProgress(submission.status) ? <Spinner label="Проверяем решение" /> : null}
        <Card title="Решение">
          <p className={styles.prose}>{submission.text}</p>
        </Card>
        <Card title="Разбор по критериям">
          {report && report.breakdown.length > 0 ? (
            <div className={styles.tableWrap}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th>Критерий</th>
                    <th>Балл</th>
                    <th>Статус</th>
                    <th>Каскад</th>
                    <th>Цитата</th>
                  </tr>
                </thead>
                <tbody>
                  {report.breakdown.map((row) => (
                    <tr key={row.checkpoint_id}>
                      <td>{row.title}</td>
                      <td>{formatScore(row.score, row.max_score)}</td>
                      <td>{stepStatusLabel(row.status)}</td>
                      <td>
                        {row.cascade ? (
                          <span className={styles.flag}>
                            Каскадная ошибка
                            {row.cascade_from && row.cascade_from.length > 0
                              ? ` ← ${row.cascade_from.join(", ")}`
                              : ""}
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td>
                        <Evidence row={row} report={report} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className={styles.lead}>Разбор появится, когда проверка закончится.</p>
          )}
        </Card>
        <Card title="Обратная связь">
          {submission.feedback ? <p className={styles.prose}>{submission.feedback}</p> : null}
          {report && report.feedback.length > 0 ? (
            <ul className={styles.feedbackList}>
              {report.feedback.map((item, index) => (
                <li key={`${item.checkpoint_id ?? "note"}-${index}`}>
                  {item.what_is_right ? <p>{item.what_is_right}</p> : null}
                  {item.error_kind && item.error_kind !== "none" ? (
                    <p className={styles.meta}>Ошибка: {errorKindLabel(item.error_kind)}</p>
                  ) : null}
                  {item.where ? <p className={styles.meta}>Где: {item.where}</p> : null}
                  {item.review_topic ? <p className={styles.meta}>Повторить: {item.review_topic}</p> : null}
                  {item.quote ? <blockquote className={styles.quote}>{item.quote}</blockquote> : null}
                </li>
              ))}
            </ul>
          ) : null}
          {!submission.feedback && (!report || report.feedback.length === 0) ? (
            <p className={styles.lead}>Отзыв ещё не готов.</p>
          ) : null}
        </Card>
        <p className={styles.switch}>
          <Link to={`/teacher/tasks/${taskId}`}>К заданию</Link>
        </p>
      </div>
    </>
  );
}

function Evidence({ row, report }: { row: CriterionBreakdown; report: FinalReport }) {
  const fromFeedback = report.feedback.find(
    (item) => item.checkpoint_id === row.checkpoint_id && item.quote?.trim(),
  );
  const quote = row.quote?.trim() || fromFeedback?.quote?.trim() || "";
  const justification = row.justification?.trim() || "";
  if (!quote) return <>—</>;
  return (
    <figure className={styles.evidence}>
      <blockquote className={styles.quote}>{quote}</blockquote>
      {justification ? <figcaption>{justification}</figcaption> : null}
    </figure>
  );
}
