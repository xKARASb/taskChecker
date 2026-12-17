import { apiRequest } from "./client";
import type { RubricState, SubmissionDetail, SubmissionSummary } from "./types";

export function getRubric(taskId: string): Promise<RubricState> {
  return apiRequest<RubricState>(`/tasks/${encodeURIComponent(taskId)}/rubric`);
}

export function rebuildRubric(taskId: string): Promise<RubricState> {
  return apiRequest<RubricState>(`/tasks/${encodeURIComponent(taskId)}/rubric/rebuild`, {
    method: "POST",
  });
}

export function listSubmissions(taskId: string): Promise<SubmissionSummary[]> {
  return apiRequest<SubmissionSummary[]>(`/tasks/${encodeURIComponent(taskId)}/submissions`);
}

export function getSubmission(submissionId: string): Promise<SubmissionDetail> {
  return apiRequest<SubmissionDetail>(`/submissions/${encodeURIComponent(submissionId)}`);
}
