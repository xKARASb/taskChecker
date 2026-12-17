import type { ReactNode } from "react";
import styles from "./Card.module.css";
import { cx } from "./cx";

type CardProps = {
  title?: ReactNode;
  children: ReactNode;
  className?: string;
};

export function Card({ title, children, className }: CardProps) {
  return (
    <section className={cx(styles.card, className)}>
      {title ? <h2 className={styles.title}>{title}</h2> : null}
      {children}
    </section>
  );
}
