import { Input } from "../components/Input";
import { Select } from "../components/Select";
import { Textarea } from "../components/Textarea";
import type { TaskFieldErrors, TaskFormValues } from "./taskFormState";
import styles from "./pages.module.css";

type TaskFieldsProps = {
  values: TaskFormValues;
  errors: TaskFieldErrors;
  disabled?: boolean;
  onChange: (patch: Partial<TaskFormValues>) => void;
};

export function TaskFields({ values, errors, disabled = false, onChange }: TaskFieldsProps) {
  return (
    <>
      <Input
        label="Название"
        name="title"
        value={values.title}
        error={errors.title}
        disabled={disabled}
        onChange={(event) => onChange({ title: event.target.value })}
      />
      <Textarea
        label="Условие"
        name="text"
        value={values.text}
        error={errors.text}
        disabled={disabled}
        onChange={(event) => onChange({ text: event.target.value })}
      />
      <Textarea
        label="Эталонное решение"
        name="reference_solution"
        value={values.reference_solution}
        error={errors.reference_solution}
        disabled={disabled}
        onChange={(event) => onChange({ reference_solution: event.target.value })}
      />
      <Input
        label="Максимальный балл"
        name="max_score"
        type="number"
        inputMode="decimal"
        min={0}
        step="any"
        value={values.max_score}
        error={errors.max_score}
        disabled={disabled}
        onChange={(event) => onChange({ max_score: event.target.value })}
      />
      <Textarea
        label="Методические указания"
        name="guidelines"
        hint="Необязательно. Учитываются при сборке критериев."
        value={values.guidelines}
        disabled={disabled}
        onChange={(event) => onChange({ guidelines: event.target.value })}
      />
      <fieldset className={styles.fieldset} disabled={disabled}>
        <legend>Параметры проверки</legend>
        <div className={styles.settings}>
          <Select
            label="Режим проверки"
            name="grading_mode"
            value={values.grading_mode}
            error={errors.grading_mode}
            options={[
              { value: "practice", label: "Практика" },
              { value: "exam", label: "Экзамен" },
            ]}
            onChange={(event) =>
              onChange({ grading_mode: event.target.value === "exam" ? "exam" : "practice" })
            }
          />
          <Select
            label="Перенос ошибки"
            name="ecf_policy"
            hint="Если шаг N неверен, а метод N+1 применён к своему промежуточному значению."
            value={values.ecf_policy}
            error={errors.ecf_policy}
            options={[
              { value: "full_score", label: "Полный балл за верный метод" },
              { value: "zero", label: "Ноль, если предыдущий шаг неверен" },
            ]}
            onChange={(event) =>
              onChange({ ecf_policy: event.target.value === "zero" ? "zero" : "full_score" })
            }
          />
          <Input
            label="Абсолютный допуск"
            name="tolerance_abs"
            type="number"
            inputMode="decimal"
            min={0}
            step="any"
            hint="Пусто — граница выключена."
            value={values.tolerance_abs}
            error={errors.tolerance_abs}
            onChange={(event) => onChange({ tolerance_abs: event.target.value })}
          />
          <Input
            label="Относительный допуск"
            name="tolerance_rel"
            type="number"
            inputMode="decimal"
            min={0}
            step="any"
            hint="Например 0,01 — это ±1%. Пусто — граница выключена."
            value={values.tolerance_rel}
            error={errors.tolerance_rel}
            onChange={(event) => onChange({ tolerance_rel: event.target.value })}
          />
          <Input
            label="Знаков после запятой"
            name="score_decimals"
            type="number"
            inputMode="numeric"
            min={0}
            max={6}
            step={1}
            value={values.score_decimals}
            error={errors.score_decimals}
            onChange={(event) => onChange({ score_decimals: event.target.value })}
          />
        </div>
      </fieldset>
    </>
  );
}
