import styles from "./Spinner.module.css";

type SpinnerProps = {
  label?: string;
};

export function Spinner({ label = "Загрузка" }: SpinnerProps) {
  return (
    <span className={styles.wrap} role="status">
      <span className={styles.spinner} aria-hidden="true" />
      <span className={styles.label}>{label}</span>
    </span>
  );
}

export function FullPageSpinner({ label }: { label: string }) {
  return (
    <div className={styles.page}>
      <Spinner label={label} />
    </div>
  );
}
