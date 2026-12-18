/** Bodies from `docs/ARCHITECTURE.md` (auth and tasks). UUIDs and datetimes are JSON strings. */

export type Teacher = {
  id: string;
  email: string;
  name: string;
};

export type RegisterRequest = {
  email: string;
  password: string;
  name: string;
};

export type LoginRequest = {
  email: string;
  password: string;
};

export type AuthResponse = {
  access_token: string;
  token_type: "bearer";
  teacher: Teacher;
};

export type GradingMode = "practice" | "exam";
export type EcfPolicy = "full_score" | "zero";

/** Teacher view. Includes the reference solution. No rubric. */
export type Task = {
  id: string;
  title: string;
  text: string;
  reference_solution: string;
  max_score: number;
  guidelines: string | null;
  version: number;
  share_token: string;
  grading_mode: GradingMode;
  tolerance_abs: number | null;
  tolerance_rel: number | null;
  ecf_policy: EcfPolicy;
  score_decimals: number;
  created_at: string;
  updated_at: string;
};

/** Student view from `GET /public/tasks/{share_token}`. */
export type PublicTask = {
  id: string;
  title: string;
  text: string;
  max_score: number;
  grading_mode: GradingMode;
  share_token: string;
};

export type TaskCreate = {
  title: string;
  text: string;
  reference_solution: string;
  max_score: number;
  guidelines?: string | null;
  grading_mode?: GradingMode;
  tolerance_abs?: number | null;
  tolerance_rel?: number | null;
  ecf_policy?: EcfPolicy;
  score_decimals?: number;
};

/** Omitted fields stay. `guidelines`, `tolerance_abs`, and `tolerance_rel` may be null. */
export type TaskUpdate = {
  title?: string;
  text?: string;
  reference_solution?: string;
  max_score?: number;
  guidelines?: string | null;
  grading_mode?: GradingMode;
  tolerance_abs?: number | null;
  tolerance_rel?: number | null;
  ecf_policy?: EcfPolicy;
  score_decimals?: number;
};

/** Rubric document from `docs/ARCHITECTURE.md`. Stored, not recomputed per submission. */
export type CheckpointType = "numeric" | "formula" | "economic_logic" | "hybrid";

export type ExpectedValue = {
  quantity: string;
  value: number;
  unit?: string | null;
  direction?: "increase" | "decrease" | null;
};

export type Checkpoint = {
  id: string;
  title: string;
  type: CheckpointType;
  max_score: number;
  depends_on: string[];
  expected_values?: ExpectedValue[];
  expected_formula?: string | null;
  alternative_formulas?: string[];
  rubric_criteria?: string[];
  common_mistakes?: string[];
  tolerance_abs?: number | null;
  tolerance_rel?: number | null;
  deterministic_max_score?: number | null;
  logic_max_score?: number | null;
};

export type RubricDocument = {
  checkpoints: Checkpoint[];
  entities?: string[];
  max_score: number;
};

export type RubricStatus = "pending" | "ready" | "needs_manual_review" | "failed";

/** Field error from `PUT /api/tasks/{id}/rubric` (422 `{errors: [{path, message}]}`). */
export type RubricPathError = {
  path: string;
  message: string;
};

/**
 * `GET`, `PUT`, and `POST .../rubric/rebuild|approve`.
 * Poll while `status` is `pending`. Grading waits until `approved` is true.
 */
export type RubricState = {
  task_version: number;
  status: RubricStatus;
  rubric: RubricDocument | null;
  error: string | null;
  approved?: boolean;
  approved_at?: string | null;
  edited?: boolean;
  rubric_revision?: number;
};

/**
 * Grading run status from the submission contract (`queued` / `processing` / `done`)
 * and the stored submission enum (`pending` / `grading` / `graded`).
 */
export type SubmissionStatus =
  | "queued"
  | "processing"
  | "done"
  | "pending"
  | "grading"
  | "graded"
  | "needs_manual_review"
  | "failed";

export type SubmissionSummary = {
  id: string;
  student_name: string;
  created_at: string;
  status: SubmissionStatus | string;
  score: number | null;
  max_score: number;
  /** True while the submission stays queued because the rubric is still a draft. */
  waiting_for_rubric?: boolean;
};

export type StepStatus =
  | "correct"
  | "incorrect"
  | "partial"
  | "methodologically_correct"
  | "skipped"
  | "needs_manual_review";

export type ErrorKind = "none" | "method" | "formula" | "arithmetic" | "economic_conclusion";

/** One row of `FinalReport.breakdown`. `quote` is the evidence span when the report includes it. */
export type CriterionBreakdown = {
  checkpoint_id: string;
  title: string;
  score: number;
  max_score: number;
  status: StepStatus | string;
  cascade: boolean;
  cascade_from?: string[];
  quote?: string | null;
  justification?: string | null;
};

export type FeedbackItem = {
  checkpoint_id?: string | null;
  what_is_right?: string;
  error_kind?: ErrorKind | string;
  where?: string;
  review_topic?: string;
  quote?: string | null;
};

/** Stage 4 document stored as the grading report. */
export type FinalReport = {
  breakdown: CriterionBreakdown[];
  final_score: number;
  max_score: number;
  feedback: FeedbackItem[];
  needs_manual_review: boolean;
  spoiler_included?: boolean;
};

/** `GET /api/submissions/{id}` teacher view. */
export type SubmissionDetail = {
  id: string;
  student_name: string;
  text: string;
  status: SubmissionStatus | string;
  created_at: string;
  score: number | null;
  max_score: number;
  report: FinalReport | null;
  feedback: string | null;
  needs_manual_review: boolean;
};
