import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TaskDetailPage } from "./TaskDetailPage";
import { jsonResponse } from "../test/jsonResponse";

vi.mock("./polling", async () => {
  const actual = await vi.importActual<typeof import("./polling")>("./polling");
  return { ...actual, POLL_INTERVAL_MS: 20 };
});

const task = {
  id: "task-1",
  title: "Издержки фирмы",
  text: "Найдите TC и MC",
  reference_solution: "TC = 150, MC = 10",
  max_score: 5,
  guidelines: "Учитывать FC",
  version: 2,
  share_token: "share-token",
  grading_mode: "practice",
  tolerance_abs: 0.01,
  tolerance_rel: 0.01,
  ecf_policy: "full_score",
  score_decimals: 2,
  created_at: "2026-12-17T10:00:00Z",
  updated_at: "2026-12-17T10:00:00Z",
};

const readyRubric = {
  task_version: 2,
  status: "ready",
  error: null,
  rubric: {
    max_score: 5,
    entities: ["TC", "MC"],
    checkpoints: [
      {
        id: "tc",
        title: "Общие издержки",
        type: "numeric",
        max_score: 2,
        depends_on: [],
      },
      {
        id: "mc",
        title: "Предельные издержки",
        type: "hybrid",
        max_score: 3,
        depends_on: ["tc"],
      },
    ],
  },
};

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderPage() {
  render(
    <MemoryRouter initialEntries={["/teacher/tasks/task-1"]}>
      <Routes>
        <Route path="/teacher/tasks/:id" element={<TaskDetailPage />} />
        <Route path="/teacher/tasks/:id/submissions/:submissionId" element={<p>Карточка работы</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("TaskDetailPage", () => {
  it("polls a pending rubric, then lists checkpoints and submissions", async () => {
    let rubricCalls = 0;
    let releaseReady: (response: Response) => void = () => {};
    const readyGate = new Promise<Response>((resolve) => {
      releaseReady = resolve;
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const path = String(url);
        if (path.endsWith("/rubric")) {
          rubricCalls += 1;
          if (rubricCalls === 1) {
            return jsonResponse(200, { task_version: 2, status: "pending", rubric: null, error: null });
          }
          return readyGate;
        }
        if (path.endsWith("/submissions")) {
          return jsonResponse(200, [
            {
              id: "sub-1",
              student_name: "Анна Иванова",
              created_at: "2026-12-17T12:00:00Z",
              status: "done",
              score: 4,
              max_score: 5,
            },
          ]);
        }
        return jsonResponse(200, task);
      }),
    );

    renderPage();

    expect(await screen.findByText("Собирается")).toBeInTheDocument();
    releaseReady(jsonResponse(200, readyRubric));
    expect(await screen.findByText("Общие издержки")).toBeInTheDocument();
    expect(screen.getByText("Число")).toBeInTheDocument();
    expect(screen.getByText("Смешанный")).toBeInTheDocument();
    expect(screen.getByText("Предельные издержки").closest("tr")).toHaveTextContent("tc");
    expect(screen.getByRole("link", { name: "Анна Иванова" })).toHaveAttribute(
      "href",
      "/teacher/tasks/task-1/submissions/sub-1",
    );
    expect(screen.getByText("Проверено")).toBeInTheDocument();
    expect(rubricCalls).toBeGreaterThan(1);
  });

  it("asks the server to rebuild the rubric", async () => {
    const user = userEvent.setup();
    let rebuilt = false;
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const path = String(url);
      if (path.endsWith("/rubric/rebuild")) {
        rebuilt = true;
        return jsonResponse(init?.method === "POST" ? 202 : 405, {
          task_version: 3,
          status: "pending",
          rubric: null,
          error: null,
        });
      }
      if (path.endsWith("/rubric")) {
        return jsonResponse(
          200,
          rebuilt ? { task_version: 3, status: "pending", rubric: null, error: null } : readyRubric,
        );
      }
      if (path.endsWith("/submissions")) return jsonResponse(200, []);
      return jsonResponse(200, task);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage();
    await screen.findByText("Общие издержки");
    await user.click(screen.getByRole("button", { name: "Пересобрать критерии" }));

    expect(await screen.findByText("Собирается")).toBeInTheDocument();
    const rebuild = fetchMock.mock.calls.find((call) => String(call[0]).endsWith("/rubric/rebuild"));
    expect(rebuild?.[1]).toMatchObject({ method: "POST" });
  });
});
