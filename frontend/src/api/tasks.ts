import { apiRequest } from "./client";
import type { PublicTask, Task, TaskCreate, TaskUpdate } from "./types";

export function listTasks(): Promise<Task[]> {
  return apiRequest<Task[]>("/tasks");
}

export function getTask(taskId: string): Promise<Task> {
  return apiRequest<Task>(`/tasks/${encodeURIComponent(taskId)}`);
}

export function createTask(body: TaskCreate): Promise<Task> {
  return apiRequest<Task>("/tasks", { method: "POST", body });
}

export function updateTask(taskId: string, body: TaskUpdate): Promise<Task> {
  return apiRequest<Task>(`/tasks/${encodeURIComponent(taskId)}`, { method: "PATCH", body });
}

export function deleteTask(taskId: string): Promise<void> {
  return apiRequest<void>(`/tasks/${encodeURIComponent(taskId)}`, { method: "DELETE" });
}

export function getPublicTask(shareToken: string, signal?: AbortSignal): Promise<PublicTask> {
  return apiRequest<PublicTask>(`/public/tasks/${encodeURIComponent(shareToken)}`, {
    auth: false,
    root: true,
    signal,
  });
}
