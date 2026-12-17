import { useState } from "react";
import { Button } from "../components/Button";
import { studentSharePath, studentShareUrl } from "./labels";
import styles from "./pages.module.css";

type ShareLinkProps = {
  shareToken: string;
  label?: string;
};

export function ShareLink({ shareToken, label = "Ссылка для студентов" }: ShareLinkProps) {
  const path = studentSharePath(shareToken);
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState(false);

  async function copy() {
    setFailed(false);
    try {
      await navigator.clipboard.writeText(studentShareUrl(shareToken));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
      setFailed(true);
    }
  }

  return (
    <div className={styles.share}>
      <div className={styles.shareText}>
        <span className={styles.shareLabel}>{label}</span>
        <a className={styles.token} href={path}>
          {path}
        </a>
        {copied ? <span className={styles.copied}>Ссылка скопирована</span> : null}
        {failed ? <span className={styles.copyFailed}>Не удалось скопировать</span> : null}
      </div>
      <Button type="button" variant="secondary" aria-label={`Копировать ссылку ${path}`} onClick={() => void copy()}>
        Копировать
      </Button>
    </div>
  );
}
