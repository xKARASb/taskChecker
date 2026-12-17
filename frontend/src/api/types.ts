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
