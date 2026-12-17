/** One in-progress or finished submission per share link. Only the receipt is stored. */

const PREFIX = "taskchecker.submission.";

export type SubmissionReceipt = {
  id: string;
  access_token: string;
};

export function submissionStorageKey(shareToken: string): string {
  return `${PREFIX}${shareToken}`;
}

export function readSubmissionReceipt(shareToken: string): SubmissionReceipt | null {
  try {
    const raw = localStorage.getItem(submissionStorageKey(shareToken));
    if (!raw) return null;
    const data: unknown = JSON.parse(raw);
    if (!isReceipt(data)) return null;
    return { id: data.id, access_token: data.access_token };
  } catch {
    return null;
  }
}

export function writeSubmissionReceipt(shareToken: string, receipt: SubmissionReceipt): void {
  localStorage.setItem(submissionStorageKey(shareToken), JSON.stringify(receipt));
}

export function clearSubmissionReceipt(shareToken: string): void {
  localStorage.removeItem(submissionStorageKey(shareToken));
}

function isReceipt(value: unknown): value is SubmissionReceipt {
  if (typeof value !== "object" || value === null) return false;
  if (!("id" in value) || !("access_token" in value)) return false;
  const id = value.id;
  const accessToken = value.access_token;
  return typeof id === "string" && id.length > 0 && typeof accessToken === "string" && accessToken.length > 0;
}
