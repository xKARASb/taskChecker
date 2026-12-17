/** Grading and rubric builds run in the background. Poll about every 2 seconds. */
export const POLL_INTERVAL_MS = 2000;

const ACTIVE_SUBMISSION = new Set(["queued", "processing", "pending", "grading"]);

export function submissionInProgress(status: string): boolean {
  return ACTIVE_SUBMISSION.has(status);
}
