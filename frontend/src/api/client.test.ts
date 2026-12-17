import { afterEach, describe, expect, it, vi } from "vitest";
import { apiBaseUrl, apiRequest, getToken, setToken, setUnauthorizedHandler } from "./client";

function jsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as Response;
}

afterEach(() => {
  setUnauthorizedHandler(null);
  setToken(null);
  vi.unstubAllGlobals();
});

describe("apiRequest", () => {
  it("sends the stored JWT and drops it on 401", async () => {
    setToken("secret-jwt");
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(401, { detail: "unauthorized" }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiRequest("/auth/me")).rejects.toMatchObject({ status: 401, detail: "unauthorized" });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`${apiBaseUrl()}/auth/me`);
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer secret-jwt");
    expect(getToken()).toBeNull();
    expect(onUnauthorized).toHaveBeenCalledOnce();
  });

  it("does not clear the session when auth is disabled", async () => {
    setToken("keep-me");
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(401, { detail: "bad credentials" })));

    await expect(
      apiRequest("/auth/login", { method: "POST", auth: false, body: { email: "a@b.c", password: "x" } }),
    ).rejects.toMatchObject({ status: 401 });

    expect(getToken()).toBe("keep-me");
    expect(onUnauthorized).not.toHaveBeenCalled();
  });
});
