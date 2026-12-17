import { ApiError } from "../api/client";

export function messageForAuthError(error: unknown, mode: "login" | "register"): string {
  if (error instanceof ApiError) {
    if (error.status === 0) return error.detail;
    if (error.status === 401) return "Неверная почта или пароль";
    if (error.status === 409) return "Преподаватель с такой почтой уже зарегистрирован";
    if (error.status === 422) return "Проверьте поля формы";
    return error.detail;
  }
  return mode === "login" ? "Не удалось войти" : "Не удалось зарегистрироваться";
}

export function pathAfterLogin(state: unknown): string {
  if (typeof state !== "object" || state === null || !("from" in state)) return "/teacher";
  const from = (state as { from?: unknown }).from;
  if (typeof from !== "object" || from === null || !("pathname" in from)) return "/teacher";
  const pathname = (from as { pathname?: unknown }).pathname;
  const search = (from as { search?: unknown }).search;
  if (typeof pathname !== "string" || !pathname.startsWith("/") || pathname.startsWith("//")) {
    return "/teacher";
  }
  if (pathname === "/login" || pathname === "/register" || pathname === "/") return "/teacher";
  return `${pathname}${typeof search === "string" ? search : ""}`;
}
