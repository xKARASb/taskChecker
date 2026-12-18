/**
 * Student submission calls. No JWT.
 * Contract: POST /public/tasks/{share_token}/submissions and
 * GET /public/submissions/{id}?access_token=...
 * Poll while status is queued or processing.
 */

import { apiRequest } from "./client";

export const SUBMISSION_POLL_MS = 2000;

export type SubmissionStatusName =
  | "queued"
  | "processing"
  | "done"
  | "needs_manual_review"
  | "failed";

export type SubmissionCriterion = {
  title: string;
  score: number;
  max_score: number;
  status: string;
};

/** 202 from POST /public/tasks/{share_token}/submissions. */
export type SubmissionCreated = {
  id: string;
  access_token: string;
  status: "queued";
};

/** Student-safe GET. No reference solution and no expected values. */
export type SubmissionView = {
  id: string;
  status: SubmissionStatusName;
  score: number | null;
  max_score: number;
  feedback: string | null;
  criteria: SubmissionCriterion[] | null;
  /** True while the work is accepted but grading waits for an approved rubric. */
  waiting_for_rubric?: boolean;
};

export type SubmissionCreate = {
  student_name: string;
  text: string;
};

export function isPendingSubmission(status: string): boolean {
  return status === "queued" || status === "processing";
}

export function createSubmission(
  shareToken: string,
  body: SubmissionCreate,
  signal?: AbortSignal,
): Promise<SubmissionCreated> {
  return apiRequest<SubmissionCreated>(`/public/tasks/${encodeURIComponent(shareToken)}/submissions`, {
    method: "POST",
    auth: false,
    root: true,
    body,
    signal,
  });
}

export function getSubmission(id: string, accessToken: string, signal?: AbortSignal): Promise<SubmissionView> {
  const query = `access_token=${encodeURIComponent(accessToken)}`;
  return apiRequest<SubmissionView>(`/public/submissions/${encodeURIComponent(id)}?${query}`, {
    auth: false,
    root: true,
    signal,
  });
}
