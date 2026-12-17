import type { EcfPolicy, GradingMode, Task, TaskCreate, TaskUpdate } from "../api/types";

export type TaskFormValues = {
  title: string;
  text: string;
  reference_solution: string;
  max_score: string;
  guidelines: string;
  grading_mode: GradingMode;
  tolerance_abs: string;
  tolerance_rel: string;
  ecf_policy: EcfPolicy;
  score_decimals: string;
};

export type TaskFieldErrors = Partial<Record<keyof TaskFormValues, string>>;

export function emptyTaskForm(): TaskFormValues {
  return {
    title: "",
    text: "",
    reference_solution: "",
    max_score: "",
    guidelines: "",
    grading_mode: "practice",
    tolerance_abs: "0.01",
    tolerance_rel: "0.01",
    ecf_policy: "full_score",
    score_decimals: "2",
  };
}

export function taskToForm(task: Task): TaskFormValues {
  return {
    title: task.title,
    text: task.text,
    reference_solution: task.reference_solution,
    max_score: String(task.max_score),
    guidelines: task.guidelines ?? "",
    grading_mode: task.grading_mode,
    tolerance_abs: task.tolerance_abs === null ? "" : String(task.tolerance_abs),
    tolerance_rel: task.tolerance_rel === null ? "" : String(task.tolerance_rel),
    ecf_policy: task.ecf_policy,
    score_decimals: String(task.score_decimals),
  };
}

function parseDecimal(raw: string): number | null {
  const normalized = raw.trim().replace(",", ".");
  if (!normalized) return null;
  const value = Number(normalized);
  if (!Number.isFinite(value)) return null;
  return value;
}

export function validateTaskForm(values: TaskFormValues): TaskFieldErrors {
  const errors: TaskFieldErrors = {};
  if (!values.title.trim()) errors.title = "Введите название";
  if (!values.text.trim()) errors.text = "Введите условие";
  if (!values.reference_solution.trim()) errors.reference_solution = "Введите эталонное решение";

  const maxScore = parseDecimal(values.max_score);
  if (maxScore === null) errors.max_score = "Укажите максимальный балл";
  else if (maxScore <= 0) errors.max_score = "Балл должен быть больше нуля";

  if (values.tolerance_abs.trim()) {
    const tolerance = parseDecimal(values.tolerance_abs);
    if (tolerance === null || tolerance < 0) {
      errors.tolerance_abs = "Допуск должен быть неотрицательным числом";
    }
  }
  if (values.tolerance_rel.trim()) {
    const tolerance = parseDecimal(values.tolerance_rel);
    if (tolerance === null || tolerance < 0) {
      errors.tolerance_rel = "Допуск должен быть неотрицательным числом";
    }
  }

  const decimals = values.score_decimals.trim();
  if (!/^\d+$/.test(decimals) || Number(decimals) > 6) {
    errors.score_decimals = "Укажите целое число от 0 до 6";
  }
  return errors;
}

function toleranceValue(raw: string): number | null {
  if (!raw.trim()) return null;
  return parseDecimal(raw);
}

export function toTaskBody(values: TaskFormValues): TaskCreate {
  const maxScore = parseDecimal(values.max_score);
  return {
    title: values.title.trim(),
    text: values.text.trim(),
    reference_solution: values.reference_solution.trim(),
    max_score: maxScore ?? 0,
    guidelines: values.guidelines.trim() || null,
    grading_mode: values.grading_mode,
    tolerance_abs: toleranceValue(values.tolerance_abs),
    tolerance_rel: toleranceValue(values.tolerance_rel),
    ecf_policy: values.ecf_policy,
    score_decimals: Number(values.score_decimals),
  };
}

export function toTaskUpdate(values: TaskFormValues): TaskUpdate {
  return toTaskBody(values);
}
