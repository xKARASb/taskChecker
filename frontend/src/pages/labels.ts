import type { CheckpointType, EcfPolicy, ErrorKind, GradingMode } from "../api/types";

const checkpointTypeLabels: Record<CheckpointType, string> = {
  numeric: "Число",
  formula: "Формула",
  economic_logic: "Экономическая логика",
  hybrid: "Смешанный",
};

const gradingModeLabels: Record<GradingMode, string> = {
  practice: "Практика",
  exam: "Экзамен",
};

const ecfPolicyLabels: Record<EcfPolicy, string> = {
  full_score: "Полный балл за верный метод",
  zero: "Ноль, если предыдущий шаг неверен",
};

const rubricStatusLabels: Record<string, string> = {
  pending: "Собирается",
  ready: "Готово",
  needs_manual_review: "Нужна ручная проверка",
  failed: "Не удалось собрать",
};

const submissionStatusLabels: Record<string, string> = {
  queued: "В очереди",
  processing: "Проверяется",
  done: "Проверено",
  pending: "В очереди",
  grading: "Проверяется",
  graded: "Проверено",
  needs_manual_review: "Нужна ручная проверка",
  failed: "Ошибка",
};

const stepStatusLabels: Record<string, string> = {
  correct: "Верно",
  incorrect: "Неверно",
  partial: "Частично",
  methodologically_correct: "Метод верный",
  skipped: "Не проверялось",
  needs_manual_review: "Нужна ручная проверка",
};

const errorKindLabels: Record<string, string> = {
  none: "Без ошибки",
  method: "Метод",
  formula: "Формула",
  arithmetic: "Арифметика",
  economic_conclusion: "Экономический вывод",
};

export function checkpointTypeLabel(type: CheckpointType | string): string {
  return checkpointTypeLabels[type as CheckpointType] ?? type;
}

export function gradingModeLabel(mode: GradingMode): string {
  return gradingModeLabels[mode];
}

export function ecfPolicyLabel(policy: EcfPolicy): string {
  return ecfPolicyLabels[policy];
}

export function rubricStatusLabel(status: string): string {
  return rubricStatusLabels[status] ?? status;
}

export function submissionStatusLabel(status: string, waitingForRubric = false): string {
  if (waitingForRubric && (status === "queued" || status === "pending")) {
    return "Ожидает подтверждения критериев";
  }
  return submissionStatusLabels[status] ?? status;
}

export function waitingForApprovalLabel(count: number): string {
  return `${count} ${pluralWork(count)} ${count % 10 === 1 && count % 100 !== 11 ? "ожидает" : "ожидают"} подтверждения критериев`;
}

function pluralWork(count: number): string {
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 === 1 && mod100 !== 11) return "работа";
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return "работы";
  return "работ";
}

export function stepStatusLabel(status: string): string {
  return stepStatusLabels[status] ?? status;
}

export function errorKindLabel(kind: ErrorKind | string | undefined): string {
  if (!kind) return errorKindLabels.none;
  return errorKindLabels[kind] ?? kind;
}

export function formatScore(score: number | null, maxScore: number, decimals = 2): string {
  const max = formatAmount(maxScore, decimals);
  if (score === null) return `— / ${max}`;
  return `${formatAmount(score, decimals)} / ${max}`;
}

export function formatAmount(value: number, decimals = 2): string {
  return new Intl.NumberFormat("ru-RU", {
    minimumFractionDigits: 0,
    maximumFractionDigits: decimals,
  }).format(value);
}

export function formatWhen(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("ru-RU", {
    timeZone: "Europe/Moscow",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function studentSharePath(shareToken: string): string {
  return `/t/${encodeURIComponent(shareToken)}`;
}

export function studentShareUrl(shareToken: string): string {
  return `${window.location.origin}${studentSharePath(shareToken)}`;
}
