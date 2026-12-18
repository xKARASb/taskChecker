import { ApiError, apiRequest } from "./client";
import type { RubricDocument, RubricPathError, RubricState, SubmissionDetail, SubmissionSummary } from "./types";

export function getRubric(taskId: string): Promise<RubricState> {
  return apiRequest<RubricState>(`/tasks/${encodeURIComponent(taskId)}/rubric`);
}

export function saveRubric(taskId: string, rubric: RubricDocument): Promise<RubricState> {
  return apiRequest<RubricState>(`/tasks/${encodeURIComponent(taskId)}/rubric`, {
    method: "PUT",
    body: { rubric },
  });
}

export function approveRubric(taskId: string): Promise<RubricState> {
  return apiRequest<RubricState>(`/tasks/${encodeURIComponent(taskId)}/rubric/approve`, {
    method: "POST",
  });
}

export function rebuildRubric(taskId: string): Promise<RubricState> {
  return apiRequest<RubricState>(`/tasks/${encodeURIComponent(taskId)}/rubric/rebuild`, {
    method: "POST",
  });
}

/** 422 field errors from rubric save. Also accepts a FastAPI `detail: [{loc, msg}]` body. */
export function rubricErrorsFrom(error: unknown): RubricPathError[] {
  if (!(error instanceof ApiError) || error.status !== 422 || !isRecord(error.body)) return [];
  const listed = pathErrors(error.body.errors);
  if (listed.length > 0) return listed;
  return pydanticErrors(error.body.detail);
}

export function listSubmissions(taskId: string): Promise<SubmissionSummary[]> {
  return apiRequest<SubmissionSummary[]>(`/tasks/${encodeURIComponent(taskId)}/submissions`);
}

export function getSubmission(submissionId: string): Promise<SubmissionDetail> {
  return apiRequest<SubmissionDetail>(`/submissions/${encodeURIComponent(submissionId)}`);
}

/** Ask the grader to run this submission again. Responds 202. */
export function regradeSubmission(submissionId: string): Promise<void> {
  return apiRequest<void>(`/submissions/${encodeURIComponent(submissionId)}/regrade`, {
    method: "POST",
  });
}

function pathErrors(value: unknown): RubricPathError[] {
  if (!Array.isArray(value)) return [];
  const errors: RubricPathError[] = [];
  for (const item of value) {
    if (!isRecord(item) || typeof item.message !== "string" || !item.message.trim()) continue;
    const path = typeof item.path === "string" ? item.path : Array.isArray(item.path) ? locToPath(item.path) : "";
    errors.push({ path, message: item.message });
  }
  return errors;
}

function pydanticErrors(value: unknown): RubricPathError[] {
  if (!Array.isArray(value)) return [];
  const errors: RubricPathError[] = [];
  for (const item of value) {
    if (!isRecord(item) || typeof item.msg !== "string" || !item.msg.trim()) continue;
    const path = Array.isArray(item.loc) ? locToPath(item.loc) : "";
    errors.push({ path, message: item.msg });
  }
  return errors;
}

function locToPath(loc: unknown[]): string {
  const parts = loc.filter((part) => part !== "body" && part !== "rubric").map((part) => String(part));
  let path = "";
  for (const part of parts) {
    if (/^\d+$/.test(part)) path += `[${part}]`;
    else path = path ? `${path}.${part}` : part;
  }
  return path;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
