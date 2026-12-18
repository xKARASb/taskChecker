import { afterEach, describe, expect, it, vi } from "vitest";
import { apiBaseUrl, setToken } from "./client";
import { ApiError } from "./client";
import {
  approveRubric,
  getRubric,
  getSubmission,
  listSubmissions,
  rebuildRubric,
  regradeSubmission,
  rubricErrorsFrom,
  saveRubric,
} from "./grading";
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

  it("saves and approves a rubric, and regrades a submission", async () => {
    setToken("secret-jwt");
    const rubric = { checkpoints: [], entities: [], max_score: 5 };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(200, { approved: false }))
      .mockResolvedValueOnce(jsonResponse(200, { approved: true }))
      .mockResolvedValueOnce(jsonResponse(202, ""));
    vi.stubGlobal("fetch", fetchMock);

    await saveRubric("task-1", rubric);
    await approveRubric("task-1");
    await regradeSubmission("sub/1");

    const [putUrl, putInit] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(putUrl).toBe(`${apiBaseUrl()}/tasks/task-1/rubric`);
    expect(putInit.method).toBe("PUT");
    expect(JSON.parse(String(putInit.body))).toEqual({ rubric });

    const [approveUrl, approveInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(approveUrl).toBe(`${apiBaseUrl()}/tasks/task-1/rubric/approve`);
    expect(approveInit.method).toBe("POST");

    const [regradeUrl, regradeInit] = fetchMock.mock.calls[2] as [string, RequestInit];
    expect(regradeUrl).toBe(`${apiBaseUrl()}/submissions/sub%2F1/regrade`);
    expect(regradeInit.method).toBe("POST");
  });

  it("reads 422 rubric field errors", () => {
    const error = new ApiError(422, "Сумма", {
      errors: [{ path: "checkpoints.0.title", message: "Введите название" }],
    });
    expect(rubricErrorsFrom(error)).toEqual([{ path: "checkpoints.0.title", message: "Введите название" }]);

    const pydantic = new ApiError(422, "validation", {
      detail: [{ loc: ["body", "rubric", "checkpoints", 1, "expected_formula"], msg: "не разбирается" }],
    });
    expect(rubricErrorsFrom(pydantic)).toEqual([
      { path: "checkpoints[1].expected_formula", message: "не разбирается" },
    ]);
    expect(rubricErrorsFrom(new ApiError(500, "no"))).toEqual([]);
  });
});
