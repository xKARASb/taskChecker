import { describe, expect, it } from "vitest";
import type { RubricDocument } from "../api/types";
import { waitingForApprovalLabel } from "./labels";
import {
  addCheckpoint,
  buildRubricDocument,
  draftFromRubric,
  errorMessage,
  moveCheckpoint,
  normalizeRubricPath,
  removeCheckpoint,
  scoreSum,
  submissionWaitsForApproval,
} from "./rubricDraft";

const rubric: RubricDocument = {
  max_score: 5,
  entities: ["MC"],
  checkpoints: [
    {
      id: "tc",
      title: "Общие издержки",
      type: "numeric",
      max_score: 2,
      depends_on: [],
      expected_values: [{ quantity: "TC", value: 150, unit: "руб." }],
      tolerance_abs: 0.5,
    },
    {
      id: "mc",
      title: "Предельные издержки",
      type: "formula",
      max_score: 3,
      depends_on: ["tc"],
      expected_formula: "MC = dTC/dQ",
      alternative_formulas: ["MC = TC'(Q)"],
    },
  ],
};

describe("rubric draft", () => {
  it("round-trips a rubric and keeps the task maximum on save", () => {
    const built = buildRubricDocument(draftFromRubric(rubric), 5);
    expect(built.ok).toBe(true);
    if (!built.ok) return;
    expect(built.rubric.max_score).toBe(5);
    expect(built.rubric.entities).toEqual(["MC"]);
    expect(built.rubric.checkpoints[0].expected_values?.[0]).toMatchObject({ quantity: "TC", value: 150, unit: "руб." });
    expect(built.rubric.checkpoints[0].tolerance_abs).toBe(0.5);
    expect(built.rubric.checkpoints[1].alternative_formulas).toEqual(["MC = TC'(Q)"]);
  });

  it("drops a dependency that would point forward after a move", () => {
    const moved = moveCheckpoint(draftFromRubric(rubric), 1, -1);
    expect(moved.checkpoints.map((item) => item.id)).toEqual(["mc", "tc"]);
    expect(moved.checkpoints[0].depends_on).toEqual([]);
    const removed = removeCheckpoint(moved, 1);
    expect(removed.checkpoints).toHaveLength(1);
    expect(scoreSum(removed)).toEqual({ sum: 3, complete: true });
  });

  it("adds a step with a fresh id", () => {
    const next = addCheckpoint(draftFromRubric(rubric));
    expect(next.checkpoints[2].id).toBe("step-3");
  });

  it("matches dotted and bracket error paths", () => {
    const errors = [{ path: "rubric.checkpoints.0.expected_formula", message: "не разбирается" }];
    expect(normalizeRubricPath(errors[0].path)).toBe("checkpoints[0].expected_formula");
    expect(errorMessage(errors, "checkpoints[0].expected_formula")).toBe("не разбирается");
  });

  it("counts work that is waiting for an approved rubric", () => {
    expect(submissionWaitsForApproval({ status: "queued" }, false)).toBe(true);
    expect(submissionWaitsForApproval({ status: "queued", waiting_for_rubric: false }, false)).toBe(false);
    expect(submissionWaitsForApproval({ status: "done", waiting_for_rubric: true }, true)).toBe(true);
    expect(submissionWaitsForApproval({ status: "queued" }, null)).toBe(false);
    expect(waitingForApprovalLabel(1)).toBe("1 работа ожидает подтверждения критериев");
    expect(waitingForApprovalLabel(2)).toBe("2 работы ожидают подтверждения критериев");
    expect(waitingForApprovalLabel(5)).toBe("5 работ ожидают подтверждения критериев");
    expect(waitingForApprovalLabel(11)).toBe("11 работ ожидают подтверждения критериев");
  });
});