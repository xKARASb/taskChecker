/**
 * Fetch wrapper. Base URL is `VITE_API_BASE_URL` (default `/api`).
 * JWT lives in localStorage. A 401 on an authenticated call drops the session.
 * Contract: frontend/README.md.
 */

const TOKEN_KEY = "taskchecker.access_token";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly body: unknown;

  constructor(status: number, detail: string, body: unknown = null) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.body = body;
  }
}

type UnauthorizedHandler = () => void;

let onUnauthorized: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  onUnauthorized = handler;
}

export function apiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;
  if (configured === undefined) return "/api";
  return configured.replace(/\/$/, "");
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export type RequestOptions = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  /** When false, no Authorization header and a 401 does not clear the session. */
  auth?: boolean;
  /**
   * Path is from the site origin, not `VITE_API_BASE_URL`.
   * Public task reads live at `/public/tasks/...`, beside `/api`.
   */
  root?: boolean;
  signal?: AbortSignal;
};

export function requestUrl(path: string, root = false): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  if (!root) return `${apiBaseUrl()}${normalized}`;
  const base = apiBaseUrl();
  if (/^https?:\/\//i.test(base)) return `${new URL(base).origin}${normalized}`;
  return normalized;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers = new Headers();
  headers.set("Accept", "application/json");
  if (options.auth !== false) {
    const token = getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }

  let body: string | undefined;
  if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await fetch(requestUrl(path, options.root), {
      method: options.method ?? (body === undefined ? "GET" : "POST"),
      headers,
      body,
      signal: options.signal,
    });
  } catch {
    throw new ApiError(0, "Нет связи с сервером");
  }

  const text = await response.text();
  const parsed = parseBody(text);
  if (!response.ok) {
    if (response.status === 401 && options.auth !== false) {
      setToken(null);
      onUnauthorized?.();
    }
    throw new ApiError(response.status, detailFromBody(parsed, text), parsed);
  }

  if (!text) return undefined as T;
  return JSON.parse(text) as T;
}

function parseBody(text: string): unknown {
  if (!text) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

function detailFromBody(data: unknown, text: string): string {
  if (!isRecord(data)) return text || "Запрос не выполнен";
  if (typeof data.detail === "string" && data.detail.trim()) return data.detail;
  if (Array.isArray(data.errors)) {
    const messages = data.errors
      .map((item) => (isRecord(item) && typeof item.message === "string" ? item.message : null))
      .filter((item): item is string => item !== null && item.trim().length > 0);
    if (messages.length > 0) return messages.join(". ");
  }
  if (Array.isArray(data.detail)) {
    const messages = data.detail
      .map((item) => (isRecord(item) && typeof item.msg === "string" ? item.msg : null))
      .filter((item): item is string => item !== null);
    if (messages.length > 0) return messages.join(". ");
  }
  return text || "Запрос не выполнен";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
