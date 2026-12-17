import { ApiError } from "../api/client";

export function messageFromError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.status === 404) return fallback;
    if (error.detail.trim()) return error.detail;
  }
  return fallback;
}
