import { apiRequest, setToken } from "./client";
import type { AuthResponse, LoginRequest, RegisterRequest, Teacher } from "./types";

export async function registerTeacher(body: RegisterRequest): Promise<Teacher> {
  const data = await apiRequest<AuthResponse>("/auth/register", {
    method: "POST",
    body,
    auth: false,
  });
  return sessionFromAuth(data);
}

export async function loginTeacher(body: LoginRequest): Promise<Teacher> {
  const data = await apiRequest<AuthResponse>("/auth/login", {
    method: "POST",
    body,
    auth: false,
  });
  return sessionFromAuth(data);
}

export function getMe(): Promise<Teacher> {
  return apiRequest<Teacher>("/auth/me");
}

async function sessionFromAuth(data: AuthResponse): Promise<Teacher> {
  if (!data.access_token) {
    throw new Error("В ответе сервера нет токена");
  }
  setToken(data.access_token);
  if (data.teacher) return data.teacher;
  return getMe();
}
