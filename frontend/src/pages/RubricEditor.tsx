import { useState, type FormEvent } from "react";
import type { CheckpointType, RubricDocument, RubricPathError, RubricStatus } from "../api/types";
import { Button } from "../components/Button";
import { Input } from "../components/Input";
import { Select } from "../components/Select";
import { formatAmount, formatWhen } from "./labels";
import {
  addCheckpoint,
  buildRubricDocument,
  draftFingerprint,
  draftFromRubric,
  emptyExpectedValue,
  emptyText,
  errorMessage,
  moveCheckpoint,
  removeCheckpoint,
  renameCheckpoint,
  scoreSum,
  scoresMatch,
  sumError,
  unmatchedErrors,
  type CheckpointDraft,
  type ExpectedValueDraft,
  type RubricDraft,
  type TextDraft,
} from "./rubricDraft";
import styles from "./pages.module.css";

const TYPE_OPTIONS: { value: CheckpointType; label: string }[] = [
  { value: "numeric", label: "Число" },
  { value: "formula", label: "Формула" },
  { value: "economic_logic", label: "Экономическая логика" },
  { value: "hybrid", label: "Смешанный" },
];

const DIRECTION_OPTIONS = [
  { value: "", label: "Не указано" },
  { value: "increase", label: "Рост" },
  { value: "decrease", label: "Снижение" },
];

const APPROVE_READY: RubricStatus[] = ["ready", "needs_manual_review"];

type RubricEditorProps = {
  rubric: RubricDocument;
  taskMaxScore: number;
  approved: boolean;
  approvedAt: string | null;
  status: RubricStatus;
  serverErrors: RubricPathError[];
  saving: boolean;
  approving: boolean;
  onSave: (rubric: RubricDocument) => Promise<boolean>;
  onApprove: () => Promise<boolean>;
  onEdit: () => void;
};

export function RubricEditor({
  rubric,
  taskMaxScore,
  approved,
  approvedAt,
  status,
  serverErrors,
  saving,
  approving,
  onSave,
  onApprove,
  onEdit,
}: RubricEditorProps) {
  const [draft, setDraft] = useState(() => draftFromRubric(rubric));
  const [baseline] = useState(() => draftFingerprint(draftFromRubric(rubric)));
  const [localErrors, setLocalErrors] = useState<RubricPathError[]>([]);
  const errors = [...localErrors, ...serverErrors];
  const dirty = draftFingerprint(draft) !== baseline;
  const { sum, complete } = scoreSum(draft);
  const matched = complete && scoresMatch(sum, taskMaxScore);
  const canApprove = approved === false && !dirty && APPROVE_READY.includes(status) && !saving && !approving;
  const loose = unmatchedErrors(errors);

  function update(next: RubricDraft) {
    setDraft(next);
    setLocalErrors([]);
    onEdit();
  }

  function patchCheckpoint(index: number, patch: Partial<CheckpointDraft>) {
    update({
      ...draft,
      checkpoints: draft.checkpoints.map((item, itemIndex) => (itemIndex === index ? { ...item, ...patch } : item)),
    });
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const built = buildRubricDocument(draft, taskMaxScore);
    if (!built.ok) {
      setLocalErrors(built.errors);
      return;
    }
    setLocalErrors([]);
    await onSave(built.rubric);
  }

  return (
    <form className={styles.stack} onSubmit={onSubmit} noValidate aria-label="Редактор критериев">
      <p className={approved ? styles.approvalOk : styles.warning} role="status">
        {approved
          ? `Подтверждён${approvedAt ? ` ${formatWhen(approvedAt)}` : ""}. Новая правка снова сделает критерии черновиком.`
          : "Черновик. Работы студентов проверяются только после подтверждения критериев."}
      </p>
      {loose.length > 0 ? (
        <ul className={styles.errorList}>
          {loose.map((item) => (
            <li key={`${item.path}:${item.message}`}>{item.message}</li>
          ))}
        </ul>
      ) : null}
      <div className={styles.checkpointList}>
        {draft.checkpoints.map((checkpoint, index) => (
          <CheckpointFields
            key={checkpoint.key}
            checkpoint={checkpoint}
            index={index}
            total={draft.checkpoints.length}
            earlier={draft.checkpoints.slice(0, index)}
            errors={errors}
            onPatch={(patch) => patchCheckpoint(index, patch)}
            onRename={(id) => update(renameCheckpoint(draft, index, id))}
            onMove={(direction) => update(moveCheckpoint(draft, index, direction))}
            onRemove={() => update(removeCheckpoint(draft, index))}
          />
        ))}
      </div>
      <div>
        <Button type="button" variant="secondary" onClick={() => update(addCheckpoint(draft))}>
          Добавить шаг
        </Button>
      </div>
      <p className={matched ? styles.sumOk : styles.sumBad} aria-live="polite">
        Сумма баллов: {formatAmount(sum)} из {formatAmount(taskMaxScore)}
        {matched ? "" : ". Сумма не совпадает с максимумом задания"}
      </p>
      {sumError(errors) ? <p className={styles.fieldError}>{sumError(errors)}</p> : null}
      <div className={styles.actions}>
        <Button type="submit" loading={saving}>
          Сохранить критерии
        </Button>
        {approved ? null : (
          <Button type="button" variant="secondary" disabled={!canApprove} loading={approving} onClick={() => void onApprove()}>
            Подтвердить критерии
          </Button>
        )}
      </div>
      {!approved && dirty ? <p className={styles.meta}>Сначала сохраните критерии, затем подтвердите их.</p> : null}
      {!approved && !dirty && !APPROVE_READY.includes(status) ? (
        <p className={styles.meta}>Подтвердить можно, когда сбор критериев завершён.</p>
      ) : null}
    </form>
  );
}

function CheckpointFields({
  checkpoint,
  index,
  total,
  earlier,
  errors,
  onPatch,
  onRename,
  onMove,
  onRemove,
}: {
  checkpoint: CheckpointDraft;
  index: number;
  total: number;
  earlier: CheckpointDraft[];
  errors: RubricPathError[];
  onPatch: (patch: Partial<CheckpointDraft>) => void;
  onRename: (id: string) => void;
  onMove: (direction: -1 | 1) => void;
  onRemove: () => void;
}) {
  const base = `checkpoints[${index}]`;
  const title = checkpoint.title.trim() || `Шаг ${index + 1}`;
  const cardError = errorMessage(errors, base);

  return (
    <fieldset className={styles.checkpoint}>
      <legend>{title}</legend>
      {cardError ? <p className={styles.fieldError}>{cardError}</p> : null}
      <div className={styles.checkpointActions}>
        <Button type="button" variant="ghost" disabled={index === 0} onClick={() => onMove(-1)}>
          Выше
        </Button>
        <Button type="button" variant="ghost" disabled={index === total - 1} onClick={() => onMove(1)}>
          Ниже
        </Button>
        <Button type="button" variant="ghost" onClick={onRemove}>
          Удалить
        </Button>
      </div>
      <div className={styles.inlineFields}>
        <Input
          label="Название"
          name={`title-${checkpoint.key}`}
          value={checkpoint.title}
          error={errorMessage(errors, `${base}.title`)}
          onChange={(event) => onPatch({ title: event.target.value })}
        />
        <Input
          label="Код"
          name={`id-${checkpoint.key}`}
          value={checkpoint.id}
          error={errorMessage(errors, `${base}.id`)}
          hint="На него ссылаются зависимости"
          onChange={(event) => onRename(event.target.value)}
        />
        <Select
          label="Тип"
          name={`type-${checkpoint.key}`}
          value={checkpoint.type}
          options={TYPE_OPTIONS}
          error={errorMessage(errors, `${base}.type`)}
          onChange={(event) => onPatch({ type: event.target.value as CheckpointType })}
        />
        <Input
          label="Максимальный балл"
          name={`max-${checkpoint.key}`}
          inputMode="decimal"
          value={checkpoint.max_score}
          error={errorMessage(errors, `${base}.max_score`)}
          onChange={(event) => onPatch({ max_score: event.target.value })}
        />
      </div>
      <fieldset className={styles.nested}>
        <legend>Зависит от</legend>
        {earlier.length === 0 ? <p className={styles.meta}>Нет предыдущих шагов.</p> : null}
        <div className={styles.checkList}>
          {earlier.map((item) => {
            const id = item.id.trim();
            if (!id) return null;
            const checked = checkpoint.depends_on.includes(id);
            return (
              <label key={item.key} className={styles.checkItem}>
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={(event) => {
                    const depends_on = event.target.checked
                      ? [...checkpoint.depends_on, id]
                      : checkpoint.depends_on.filter((dep) => dep !== id);
                    onPatch({ depends_on });
                  }}
                />
                <span>
                  {item.title.trim() || "Без названия"} <span className={styles.token}>{id}</span>
                </span>
              </label>
            );
          })}
        </div>
        {errorMessage(errors, `${base}.depends_on`) ? (
          <p className={styles.fieldError}>{errorMessage(errors, `${base}.depends_on`)}</p>
        ) : null}
      </fieldset>
      <ExpectedValues
        base={base}
        values={checkpoint.expected_values}
        toleranceAbs={checkpoint.tolerance_abs}
        toleranceRel={checkpoint.tolerance_rel}
        errors={errors}
        onChange={(expected_values) => onPatch({ expected_values })}
        onTolerance={(patch) => onPatch(patch)}
      />
      {checkpoint.type === "hybrid" ? (
        <div className={styles.inlineFields}>
          <Input
            label="Баллы за число и формулу"
            name={`det-${checkpoint.key}`}
            inputMode="decimal"
            value={checkpoint.deterministic_max_score}
            error={errorMessage(errors, `${base}.deterministic_max_score`)}
            hint="Вместе с баллами за логику дают максимум шага"
            onChange={(event) => onPatch({ deterministic_max_score: event.target.value })}
          />
          <Input
            label="Баллы за логику"
            name={`logic-${checkpoint.key}`}
            inputMode="decimal"
            value={checkpoint.logic_max_score}
            error={errorMessage(errors, `${base}.logic_max_score`)}
            onChange={(event) => onPatch({ logic_max_score: event.target.value })}
          />
        </div>
      ) : null}
      <Input
        label="Ожидаемая формула"
        name={`formula-${checkpoint.key}`}
        value={checkpoint.expected_formula}
        error={errorMessage(errors, `${base}.expected_formula`)}
        hint="Выражение, которое понимает sympy"
        onChange={(event) => onPatch({ expected_formula: event.target.value })}
      />
      <TextList
        legend="Другие допустимые формулы"
        addLabel="Добавить формулу"
        placeholder="MC = dTC/dQ"
        items={checkpoint.alternative_formulas}
        errors={errors}
        path={`${base}.alternative_formulas`}
        onChange={(alternative_formulas) => onPatch({ alternative_formulas })}
      />
      <TextList
        legend="Что оцениваем"
        addLabel="Добавить критерий"
        placeholder="Верно объясняет смысл величины"
        items={checkpoint.rubric_criteria}
        errors={errors}
        path={`${base}.rubric_criteria`}
        onChange={(rubric_criteria) => onPatch({ rubric_criteria })}
      />
      <TextList
        legend="Типичные ошибки"
        addLabel="Добавить ошибку"
        placeholder="Путает средние и предельные издержки"
        items={checkpoint.common_mistakes}
        errors={errors}
        path={`${base}.common_mistakes`}
        onChange={(common_mistakes) => onPatch({ common_mistakes })}
      />
    </fieldset>
  );
}

function ExpectedValues({
  base,
  values,
  toleranceAbs,
  toleranceRel,
  errors,
  onChange,
  onTolerance,
}: {
  base: string;
  values: ExpectedValueDraft[];
  toleranceAbs: string;
  toleranceRel: string;
  errors: RubricPathError[];
  onChange: (values: ExpectedValueDraft[]) => void;
  onTolerance: (patch: Pick<CheckpointDraft, "tolerance_abs" | "tolerance_rel">) => void;
}) {
  return (
    <fieldset className={styles.nested}>
      <legend>Ожидаемые значения</legend>
      <div className={styles.inlineFields}>
        <Input
          label="Абсолютный допуск"
          name={`${base}-tol-abs`}
          inputMode="decimal"
          value={toleranceAbs}
          error={errorMessage(errors, `${base}.tolerance_abs`)}
          hint="Пусто — допуск задания"
          onChange={(event) => onTolerance({ tolerance_abs: event.target.value, tolerance_rel: toleranceRel })}
        />
        <Input
          label="Относительный допуск"
          name={`${base}-tol-rel`}
          inputMode="decimal"
          value={toleranceRel}
          error={errorMessage(errors, `${base}.tolerance_rel`)}
          hint="Пусто — допуск задания"
          onChange={(event) => onTolerance({ tolerance_abs: toleranceAbs, tolerance_rel: event.target.value })}
        />
      </div>
      {values.map((item, valueIndex) => {
        const path = `${base}.expected_values[${valueIndex}]`;
        return (
          <div key={item.key} className={styles.valueGrid}>
            <Input
              label="Величина"
              name={`qty-${item.key}`}
              value={item.quantity}
              error={errorMessage(errors, `${path}.quantity`)}
              onChange={(event) => replaceValue(values, valueIndex, { quantity: event.target.value }, onChange)}
            />
            <Input
              label="Значение"
              name={`val-${item.key}`}
              inputMode="decimal"
              value={item.value}
              error={errorMessage(errors, `${path}.value`)}
              onChange={(event) => replaceValue(values, valueIndex, { value: event.target.value }, onChange)}
            />
            <Input
              label="Единица"
              name={`unit-${item.key}`}
              value={item.unit}
              error={errorMessage(errors, `${path}.unit`)}
              placeholder="руб./шт."
              onChange={(event) => replaceValue(values, valueIndex, { unit: event.target.value }, onChange)}
            />
            <Select
              label="Направление"
              name={`dir-${item.key}`}
              value={item.direction}
              options={DIRECTION_OPTIONS}
              error={errorMessage(errors, `${path}.direction`)}
              onChange={(event) =>
                replaceValue(
                  values,
                  valueIndex,
                  { direction: event.target.value as ExpectedValueDraft["direction"] },
                  onChange,
                )
              }
            />
            <Button
              type="button"
              variant="ghost"
              onClick={() => onChange(values.filter((row) => row.key !== item.key))}
            >
              Удалить значение
            </Button>
          </div>
        );
      })}
      {errorMessage(errors, `${base}.expected_values`) ? (
        <p className={styles.fieldError}>{errorMessage(errors, `${base}.expected_values`)}</p>
      ) : null}
      <div>
        <Button type="button" variant="secondary" onClick={() => onChange([...values, emptyExpectedValue()])}>
          Добавить значение
        </Button>
      </div>
    </fieldset>
  );
}

function replaceValue(
  values: ExpectedValueDraft[],
  index: number,
  patch: Partial<ExpectedValueDraft>,
  onChange: (values: ExpectedValueDraft[]) => void,
) {
  onChange(values.map((item, itemIndex) => (itemIndex === index ? { ...item, ...patch } : item)));
}

function TextList({
  legend,
  addLabel,
  placeholder,
  items,
  errors,
  path,
  onChange,
}: {
  legend: string;
  addLabel: string;
  placeholder: string;
  items: TextDraft[];
  errors: RubricPathError[];
  path: string;
  onChange: (items: TextDraft[]) => void;
}) {
  return (
    <fieldset className={styles.nested}>
      <legend>{legend}</legend>
      {items.map((item, itemIndex) => (
        <div key={item.key} className={styles.listRow}>
          <Input
            label={`${legend}, пункт ${itemIndex + 1}`}
            name={`${path}-${item.key}`}
            value={item.text}
            placeholder={placeholder}
            error={errorMessage(errors, `${path}[${itemIndex}]`) ?? errorMessage(errors, `${path}.${itemIndex}`)}
            onChange={(event) =>
              onChange(items.map((row) => (row.key === item.key ? { ...row, text: event.target.value } : row)))
            }
          />
          <Button type="button" variant="ghost" onClick={() => onChange(items.filter((row) => row.key !== item.key))}>
            Удалить
          </Button>
        </div>
      ))}
      {errorMessage(errors, path) ? <p className={styles.fieldError}>{errorMessage(errors, path)}</p> : null}
      <div>
        <Button type="button" variant="secondary" onClick={() => onChange([...items, emptyText()])}>
          {addLabel}
        </Button>
      </div>
    </fieldset>
  );
}
