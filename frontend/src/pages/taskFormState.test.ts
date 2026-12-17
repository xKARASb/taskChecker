import { describe, expect, it } from "vitest";
import { emptyTaskForm, toTaskBody, validateTaskForm } from "./taskFormState";

describe("task form", () => {
  it("requires the statement and treats a blank tolerance as off", () => {
    const values = {
      ...emptyTaskForm(),
      title: "Издержки",
      text: "  ",
      reference_solution: "TC = 150",
      max_score: "5",
      tolerance_abs: "",
      tolerance_rel: "0,01",
      grading_mode: "exam" as const,
      ecf_policy: "zero" as const,
    };
    expect(validateTaskForm(values).text).toBe("Введите условие");

    const valid = { ...values, text: "Найдите MC" };
    expect(validateTaskForm(valid)).toEqual({});
    expect(toTaskBody(valid)).toMatchObject({
      title: "Издержки",
      text: "Найдите MC",
      max_score: 5,
      guidelines: null,
      grading_mode: "exam",
      tolerance_abs: null,
      tolerance_rel: 0.01,
      ecf_policy: "zero",
      score_decimals: 2,
    });
  });
});
