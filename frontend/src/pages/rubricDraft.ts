import type {
  Checkpoint,
  CheckpointType,
  ExpectedValue,
  RubricDocument,
  RubricPathError,
} from "../api/types";

export type ExpectedValueDraft = {
  key: string;
  quantity: string;
  value: string;
  unit: string;
  direction: "" | "increase" | "decrease";
};

export type TextDraft = {
  key: string;
  text: string;
};

export type CheckpointDraft = {
  key: string;
  id: string;
  title: string;
  type: CheckpointType;
  max_score: string;
  depends_on: string[];
  expected_values: ExpectedValueDraft[];
  expected_formula: string;
  alternative_formulas: TextDraft[];
  rubric_criteria: TextDraft[];
  common_mistakes: TextDraft[];
  tolerance_abs: string;
  tolerance_rel: string;
  deterministic_max_score: string;
  logic_max_score: string;
};

export type RubricDraft = {
  checkpoints: CheckpointDraft[];
  entities: string[];
};

let keySeq = 0;

function nextKey(prefix: string): string {
  keySeq += 1;
  return `${prefix}-${keySeq}`;
}

function numberText(value: number | null | undefined): string {
  if (value === null || value === undefined) return "";
  return String(value);
}

function textDrafts(values: string[] | undefined): TextDraft[] {
  return (values ?? []).map((text) => ({ key: nextKey("line"), text }));
}

export function emptyText(): TextDraft {
  return { key: nextKey("line"), text: "" };
}

export function emptyExpectedValue(): ExpectedValueDraft {
  return { key: nextKey("value"), quantity: "", value: "", unit: "", direction: "" };
}

export function checkpointFromDocument(checkpoint: Checkpoint): CheckpointDraft {
  return {
    key: nextKey("step"),
    id: checkpoint.id,
    title: checkpoint.title,
    type: checkpoint.type,
    max_score: numberText(checkpoint.max_score),
    depends_on: [...checkpoint.depends_on],
    expected_values: (checkpoint.expected_values ?? []).map((item) => ({
      key: nextKey("value"),
      quantity: item.quantity,
      value: numberText(item.value),
      unit: item.unit ?? "",
      direction: item.direction === "increase" || item.direction === "decrease" ? item.direction : "",
    })),
    expected_formula: checkpoint.expected_formula ?? "",
    alternative_formulas: textDrafts(checkpoint.alternative_formulas),
    rubric_criteria: textDrafts(checkpoint.rubric_criteria),
    common_mistakes: textDrafts(checkpoint.common_mistakes),
    tolerance_abs: numberText(checkpoint.tolerance_abs),
    tolerance_rel: numberText(checkpoint.tolerance_rel),
    deterministic_max_score: numberText(checkpoint.deterministic_max_score),
    logic_max_score: numberText(checkpoint.logic_max_score),
  };
}

export function draftFromRubric(rubric: RubricDocument): RubricDraft {
  return {
    checkpoints: rubric.checkpoints.map(checkpointFromDocument),
    entities: [...(rubric.entities ?? [])],
  };
}

export function emptyCheckpoint(id: string): CheckpointDraft {
  return {
    key: nextKey("step"),
    id,
    title: "",
    type: "numeric",
    max_score: "",
    depends_on: [],
    expected_values: [],
    expected_formula: "",
    alternative_formulas: [],
    rubric_criteria: [],
    common_mistakes: [],
    tolerance_abs: "",
    tolerance_rel: "",
    deterministic_max_score: "",
    logic_max_score: "",
  };
}

export function nextCheckpointId(checkpoints: CheckpointDraft[]): string {
  const ids = new Set(checkpoints.map((item) => item.id));
  let n = checkpoints.length + 1;
  let id = `step-${n}`;
  while (ids.has(id)) {
    n += 1;
    id = `step-${n}`;
  }
  return id;
}

export function addCheckpoint(draft: RubricDraft): RubricDraft {
  return { ...draft, checkpoints: [...draft.checkpoints, emptyCheckpoint(nextCheckpointId(draft.checkpoints))] };
}

export function removeCheckpoint(draft: RubricDraft, index: number): RubricDraft {
  const removed = draft.checkpoints[index]?.id;
  const checkpoints = draft.checkpoints
    .filter((_, itemIndex) => itemIndex !== index)
    .map((item) => ({
      ...item,
      depends_on: removed ? item.depends_on.filter((dep) => dep !== removed) : item.depends_on,
    }));
  return { ...draft, checkpoints: pruneDepends(checkpoints) };
}

export function moveCheckpoint(draft: RubricDraft, index: number, direction: -1 | 1): RubricDraft {
  const nextIndex = index + direction;
  if (nextIndex < 0 || nextIndex >= draft.checkpoints.length) return draft;
  const checkpoints = draft.checkpoints.slice();
  const [item] = checkpoints.splice(index, 1);
  checkpoints.splice(nextIndex, 0, item);
  return { ...draft, checkpoints: pruneDepends(checkpoints) };
}

function pruneDepends(checkpoints: CheckpointDraft[]): CheckpointDraft[] {
  const seen: string[] = [];
  return checkpoints.map((item) => {
    const depends_on = item.depends_on.filter((dep) => dep !== item.id && seen.includes(dep));
    if (item.id) seen.push(item.id);
    return depends_on.length === item.depends_on.length ? item : { ...item, depends_on };
  });
}

export function renameCheckpoint(draft: RubricDraft, index: number, id: string): RubricDraft {
  const previous = draft.checkpoints[index]?.id ?? "";
  return {
    ...draft,
    checkpoints: draft.checkpoints.map((item, itemIndex) => {
      if (itemIndex === index) return { ...item, id };
      if (!previous || previous === id) return item;
      return {
        ...item,
        depends_on: item.depends_on.map((dep) => (dep === previous ? id : dep)),
      };
    }),
  };
}

export function parseDecimal(raw: string): number | null {
  const normalized = raw.trim().replace(/\s+/g, "").replace(",", ".");
  if (!normalized) return null;
  const value = Number(normalized);
  return Number.isFinite(value) ? value : null;
}

export function scoreSum(draft: RubricDraft): { sum: number; complete: boolean } {
  let sum = 0;
  let complete = draft.checkpoints.length > 0;
  for (const checkpoint of draft.checkpoints) {
    const value = parseDecimal(checkpoint.max_score);
    if (value === null) complete = false;
    else sum += value;
  }
  return { sum, complete };
}

export function scoresMatch(sum: number, taskMax: number): boolean {
  return Math.abs(sum - taskMax) <= 1e-6;
}

/** Ignores React keys so an untouched editor is not dirty. */
export function draftFingerprint(draft: RubricDraft): string {
  return JSON.stringify({
    entities: draft.entities,
    checkpoints: draft.checkpoints.map((checkpoint) => ({
      id: checkpoint.id,
      title: checkpoint.title,
      type: checkpoint.type,
      max_score: checkpoint.max_score,
      depends_on: checkpoint.depends_on,
      expected_values: checkpoint.expected_values.map((item) => ({
        quantity: item.quantity,
        value: item.value,
        unit: item.unit,
        direction: item.direction,
      })),
      expected_formula: checkpoint.expected_formula,
      alternative_formulas: checkpoint.alternative_formulas.map((item) => item.text),
      rubric_criteria: checkpoint.rubric_criteria.map((item) => item.text),
      common_mistakes: checkpoint.common_mistakes.map((item) => item.text),
      tolerance_abs: checkpoint.tolerance_abs,
      tolerance_rel: checkpoint.tolerance_rel,
      deterministic_max_score: checkpoint.deterministic_max_score,
      logic_max_score: checkpoint.logic_max_score,
    })),
  });
}

type BuildResult = { ok: true; rubric: RubricDocument } | { ok: false; errors: RubricPathError[] };

export function buildRubricDocument(draft: RubricDraft, taskMaxScore: number): BuildResult {
  const errors: RubricPathError[] = [];
  if (draft.checkpoints.length === 0) {
    errors.push({ path: "checkpoints", message: "Добавьте хотя бы один шаг" });
  }
  const seenIds = new Set<string>();
  const checkpoints: Checkpoint[] = draft.checkpoints.map((checkpoint, index) => {
    const base = `checkpoints[${index}]`;
    const id = checkpoint.id.trim();
    const title = checkpoint.title.trim();
    if (!id) errors.push({ path: `${base}.id`, message: "Введите код шага" });
    else if (seenIds.has(id)) errors.push({ path: `${base}.id`, message: "Код шага должен быть уникальным" });
    if (id) seenIds.add(id);
    if (!title) errors.push({ path: `${base}.title`, message: "Введите название шага" });

    const maxScore = parseDecimal(checkpoint.max_score);
    if (maxScore === null) errors.push({ path: `${base}.max_score`, message: "Введите максимальный балл" });
    else if (maxScore < 0) errors.push({ path: `${base}.max_score`, message: "Балл не может быть отрицательным" });

    const toleranceAbs = optionalNumber(checkpoint.tolerance_abs, `${base}.tolerance_abs`, errors, "Абсолютный допуск");
    const toleranceRel = optionalNumber(checkpoint.tolerance_rel, `${base}.tolerance_rel`, errors, "Относительный допуск");

    const expectedValues: ExpectedValue[] = [];
    checkpoint.expected_values.forEach((item, valueIndex) => {
      const valuePath = `${base}.expected_values[${valueIndex}]`;
      const quantity = item.quantity.trim();
      const value = parseDecimal(item.value);
      if (!quantity) errors.push({ path: `${valuePath}.quantity`, message: "Введите название величины" });
      if (value === null) errors.push({ path: `${valuePath}.value`, message: "Введите число" });
      if (!quantity || value === null) return;
      const entry: ExpectedValue = { quantity, value };
      const unit = item.unit.trim();
      if (unit) entry.unit = unit;
      if (item.direction) entry.direction = item.direction;
      expectedValues.push(entry);
    });

    const built: Checkpoint = {
      id,
      title,
      type: checkpoint.type,
      max_score: maxScore ?? 0,
      depends_on: checkpoint.depends_on.filter((dep) => dep.trim()),
      expected_values: expectedValues,
      expected_formula: checkpoint.expected_formula.trim() || null,
      alternative_formulas: filled(checkpoint.alternative_formulas),
      rubric_criteria: filled(checkpoint.rubric_criteria),
      common_mistakes: filled(checkpoint.common_mistakes),
      tolerance_abs: toleranceAbs,
      tolerance_rel: toleranceRel,
    };

    if (checkpoint.type === "hybrid") {
      const deterministic = requiredNumber(
        checkpoint.deterministic_max_score,
        `${base}.deterministic_max_score`,
        errors,
        "Укажите баллы за число и формулу",
      );
      const logic = requiredNumber(
        checkpoint.logic_max_score,
        `${base}.logic_max_score`,
        errors,
        "Укажите баллы за логику",
      );
      built.deterministic_max_score = deterministic;
      built.logic_max_score = logic;
    }

    return built;
  });

  if (errors.length > 0) return { ok: false, errors };
  return {
    ok: true,
    rubric: {
      checkpoints,
      entities: draft.entities,
      max_score: taskMaxScore,
    },
  };
}

function filled(items: TextDraft[]): string[] {
  return items.map((item) => item.text.trim()).filter((item) => item.length > 0);
}

function optionalNumber(raw: string, path: string, errors: RubricPathError[], label: string): number | null {
  if (!raw.trim()) return null;
  const value = parseDecimal(raw);
  if (value === null || value < 0) {
    errors.push({ path, message: `${label}: введите неотрицательное число` });
    return null;
  }
  return value;
}

function requiredNumber(raw: string, path: string, errors: RubricPathError[], blankMessage: string): number | null {
  if (!raw.trim()) {
    errors.push({ path, message: blankMessage });
    return null;
  }
  const value = parseDecimal(raw);
  if (value === null || value < 0) {
    errors.push({ path, message: "Введите неотрицательное число" });
    return null;
  }
  return value;
}

export function normalizeRubricPath(path: string): string {
  let value = path.trim().replace(/^\$\.?/, "");
  value = value.replace(/^(?:body\.|rubric\.)+/g, "");
  value = value.replace(/\.(\d+)(?=\.|\[|$)/g, "[$1]");
  return value;
}

export function errorMessage(errors: RubricPathError[], path: string): string | undefined {
  const target = normalizeRubricPath(path);
  const messages = errors.filter((item) => normalizeRubricPath(item.path) === target).map((item) => item.message);
  return messages.length > 0 ? messages.join(" ") : undefined;
}

export function sumError(errors: RubricPathError[]): string | undefined {
  return errorMessage(errors, "max_score") ?? errorMessage(errors, "checkpoints");
}

/** Errors that do not belong to the sum line or a checkpoint field. */
export function unmatchedErrors(errors: RubricPathError[]): RubricPathError[] {
  return errors.filter((item) => {
    const path = normalizeRubricPath(item.path);
    if (!path || path === "max_score" || path === "checkpoints") return false;
    return !path.startsWith("checkpoints[");
  });
}

export function submissionWaitsForApproval(
  submission: { status: string; waiting_for_rubric?: boolean },
  rubricApproved: boolean | null,
): boolean {
  if (submission.waiting_for_rubric === true) return true;
  if (submission.waiting_for_rubric === false) return false;
  if (rubricApproved !== false) return false;
  return submission.status === "queued" || submission.status === "pending";
}
