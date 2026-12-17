import { afterEach, describe, expect, it, vi } from "vitest";
import { apiBaseUrl, setToken } from "./client";
import { getRubric, getSubmission, listSubmissions, rebuildRubric } from "./grading";
import { jsonResponse } from "../test/jsonResponse";

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

describe("rubric and submission paths", () => {
  it("loads and rebuilds a rubric with the teacher token", async () => {
    setToken("secret-jwt");
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(200, { task_version: 1, status: "pending", rubric: null, error: null }))
      .mockResolvedValueOnce(jsonResponse(202, { task_version: 1, status: "pending", rubric: null, error: null }));
    vi.stubGlobal("fetch", fetchMock);

    await getRubric("task/1");
    await rebuildRubric("task/1");

    const [getUrl, getInit] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(getUrl).toBe(`${apiBaseUrl()}/tasks/task%2F1/rubric`);
    expect(new Headers(getInit.headers).get("Authorization")).toBe("Bearer secret-jwt");

    const [postUrl, postInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(postUrl).toBe(`${apiBaseUrl()}/tasks/task%2F1/rubric/rebuild`);
    expect(postInit.method).toBe("POST");
  });

  it("lists task submissions and reads one submission", async () => {
    setToken("secret-jwt");
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(200, []))
      .mockResolvedValueOnce(jsonResponse(200, { id: "sub 1" }));
    vi.stubGlobal("fetch", fetchMock);

    await listSubmissions("task-1");
    await getSubmission("sub 1");

    expect(fetchMock.mock.calls[0][0]).toBe(`${apiBaseUrl()}/tasks/task-1/submissions`);
    expect(fetchMock.mock.calls[1][0]).toBe(`${apiBaseUrl()}/submissions/sub%201`);
  });
});
