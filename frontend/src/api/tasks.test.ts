import { afterEach, describe, expect, it, vi } from "vitest";
import { apiBaseUrl, setToken } from "./client";
import { getPublicTask, listTasks } from "./tasks";

function jsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as Response;
}

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

describe("task paths", () => {
  it("lists teacher tasks under the API base", async () => {
    setToken("secret-jwt");
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, []));
    vi.stubGlobal("fetch", fetchMock);

    await listTasks();

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`${apiBaseUrl()}/tasks`);
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer secret-jwt");
  });

  it("reads a public task from the site root without a token", async () => {
    setToken("secret-jwt");
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(200, {
        id: "1",
        title: "Издержки",
        text: "Условие",
        max_score: 5,
        grading_mode: "practice",
        share_token: "tok en",
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getPublicTask("tok en");

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/public/tasks/tok%20en");
    expect(new Headers(init.headers).get("Authorization")).toBeNull();
  });
});
