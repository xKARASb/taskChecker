import { afterEach, describe, expect, it, vi } from "vitest";
import { getToken, setToken } from "./client";
import { createSubmission, getSubmission } from "./submissions";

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

describe("submission paths", () => {
  it("posts a solution without the teacher token", async () => {
    setToken("secret-jwt");
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(202, { id: "sub-1", access_token: "gate", status: "queued" }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const created = await createSubmission("tok en", {
      student_name: "Анна",
      text: "MC = 10 руб.",
    });

    expect(created).toEqual({ id: "sub-1", access_token: "gate", status: "queued" });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/public/tasks/tok%20en/submissions");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("Authorization")).toBeNull();
    expect(JSON.parse(String(init.body))).toEqual({ student_name: "Анна", text: "MC = 10 руб." });
    expect(getToken()).toBe("secret-jwt");
  });

  it("reads status with the access token and does not drop a teacher session on 401", async () => {
    setToken("secret-jwt");
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(401, { detail: "bad token" }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getSubmission("id/1", "a b")).rejects.toMatchObject({ status: 401 });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/public/submissions/id%2F1?access_token=a%20b");
    expect(init.method).toBe("GET");
    expect(new Headers(init.headers).get("Authorization")).toBeNull();
    expect(getToken()).toBe("secret-jwt");
  });
});
