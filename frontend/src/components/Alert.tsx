import type { ReactNode } from "react";
import styles from "./Alert.module.css";

type Tone = "error" | "info" | "success";

type AlertProps = {
  tone?: Tone;
  children: ReactNode;
};

export function Alert({ tone = "info", children }: AlertProps) {
  return <div className={`${styles.alert} ${styles[tone]}`} role="alert">{children}</div>;
}
