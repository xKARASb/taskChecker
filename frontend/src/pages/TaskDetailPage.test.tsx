import { render, screen, within } from "@testing-library/react";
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
    let releaseReady: () => void = () => {};
    const readyGate = new Promise<void>((resolve) => {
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
          await readyGate;
          return jsonResponse(200, readyRubric);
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
    releaseReady();
    expect(await screen.findByDisplayValue("Общие издержки")).toBeInTheDocument();
    const types = screen.getAllByLabelText("Тип");
    expect(types[0]).toHaveValue("numeric");
    expect(types[1]).toHaveValue("hybrid");
    expect(screen.getByRole("group", { name: "Предельные издержки" })).toHaveTextContent("tc");
    expect(screen.getByText("Черновик")).toBeInTheDocument();
    expect(screen.getByText(/проверяются только после подтверждения/)).toBeInTheDocument();
    expect(screen.getByText(/Сумма баллов: 5 из 5/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Анна Иванова" })).toHaveAttribute(
      "href",
      "/teacher/tasks/task-1/submissions/sub-1",
    );
    expect(screen.getByText("Проверено")).toBeInTheDocument();
    expect(rubricCalls).toBeGreaterThan(1);
  });

  it("picks up a submission that arrives while the rubric is still a draft", async () => {
    let submissionCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const path = String(url);
        if (path.endsWith("/rubric")) {
          return jsonResponse(200, {
            ...readyRubric,
            approved: false,
            approved_at: null,
            edited: false,
            rubric_revision: 1,
          });
        }
        if (path.endsWith("/submissions")) {
          submissionCalls += 1;
          if (submissionCalls === 1) return jsonResponse(200, []);
          return jsonResponse(200, [
            {
              id: "sub-wait",
              student_name: "Пётр",
              created_at: "2026-12-18T09:00:00Z",
              status: "queued",
              score: null,
              max_score: 5,
              waiting_for_rubric: true,
            },
          ]);
        }
        return jsonResponse(200, task);
      }),
    );

    renderPage();
    expect(await screen.findByText("Пока нет работ.")).toBeInTheDocument();
    expect(await screen.findByText("1 работа ожидает подтверждения критериев")).toBeInTheDocument();
    expect(screen.getByText("Ожидает подтверждения критериев")).toBeInTheDocument();
    expect(submissionCalls).toBeGreaterThan(1);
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
    await screen.findByDisplayValue("Общие издержки");
    await user.click(screen.getByRole("button", { name: "Пересобрать критерии" }));

    expect(await screen.findByText("Собирается")).toBeInTheDocument();
    const rebuild = fetchMock.mock.calls.find((call) => String(call[0]).endsWith("/rubric/rebuild"));
    expect(rebuild?.[1]).toMatchObject({ method: "POST" });
  });

  it("shows a 422 next to the field, then approves the draft", async () => {
    const user = userEvent.setup();
    const draft = {
      ...readyRubric,
      approved: false,
      approved_at: null,
      edited: false,
      rubric_revision: 4,
      rubric: {
        max_score: 5,
        entities: ["TC"],
        checkpoints: [
          {
            id: "tc",
            title: "Общие издержки",
            type: "numeric",
            max_score: 2,
            depends_on: [],
            expected_formula: "TC = FC + VC",
          },
          {
            id: "mc",
            title: "Предельные издержки",
            type: "numeric",
            max_score: 3,
            depends_on: ["tc"],
          },
        ],
      },
    };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const path = String(url);
      if (path.endsWith("/rubric/approve")) {
        return jsonResponse(200, {
          ...draft,
          approved: true,
          approved_at: "2026-12-18T10:00:00Z",
          edited: true,
          rubric_revision: 4,
        });
      }
      if (path.endsWith("/rubric") && init?.method === "PUT") {
        return jsonResponse(422, {
          errors: [
            { path: "checkpoints[0].expected_formula", message: "Формула не разбирается" },
            { path: "max_score", message: "Сумма баллов должна равняться максимуму задания" },
          ],
        });
      }
      if (path.endsWith("/submissions")) {
        return jsonResponse(200, [
          {
            id: "sub-wait",
            student_name: "Пётр",
            created_at: "2026-12-18T09:00:00Z",
            status: "queued",
            score: null,
            max_score: 5,
          },
          {
            id: "sub-wait-2",
            student_name: "Ольга",
            created_at: "2026-12-18T09:05:00Z",
            status: "queued",
            score: null,
            max_score: 5,
            waiting_for_rubric: true,
          },
        ]);
      }
      if (path.endsWith("/rubric")) return jsonResponse(200, draft);
      return jsonResponse(200, task);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage();
    expect(await screen.findByText("2 работы ожидают подтверждения критериев")).toBeInTheDocument();
    expect(screen.getAllByText("Ожидает подтверждения критериев")).toHaveLength(2);

    await user.click(screen.getByRole("button", { name: "Сохранить критерии" }));
    expect(await screen.findByText("Формула не разбирается")).toBeInTheDocument();
    expect(screen.getByText("Сумма баллов должна равняться максимуму задания")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find((call) => (call[1] as RequestInit | undefined)?.method === "PUT");
    expect(JSON.parse(String((put?.[1] as RequestInit).body)).rubric.max_score).toBe(5);

    await user.click(screen.getByRole("button", { name: "Подтвердить критерии" }));
    expect(await screen.findByText("Подтверждён")).toBeInTheDocument();
    expect(screen.queryByText(/проверяются только после подтверждения/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Подтвердить критерии" })).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some((call) => String(call[0]).endsWith("/rubric/approve"))).toBe(true);
  });

  it("reorders and removes checkpoints", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const path = String(url);
        if (path.endsWith("/rubric")) return jsonResponse(200, { ...readyRubric, approved: false });
        if (path.endsWith("/submissions")) return jsonResponse(200, []);
        return jsonResponse(200, task);
      }),
    );
    renderPage();
    const marginal = await screen.findByRole("group", { name: "Предельные издержки" });
    await user.click(within(marginal).getByRole("button", { name: "Выше" }));
    expect(within(screen.getByRole("group", { name: "Предельные издержки" })).queryByRole("checkbox")).not.toBeInTheDocument();

    await user.click(within(screen.getByRole("group", { name: "Общие издержки" })).getByRole("button", { name: "Удалить" }));
    expect(screen.queryByRole("group", { name: "Общие издержки" })).not.toBeInTheDocument();
    expect(screen.getByText(/Сумма баллов: 3 из 5/)).toBeInTheDocument();
    expect(screen.getByText(/не совпадает с максимумом задания/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Добавить шаг" }));
    expect(screen.getByDisplayValue("step-2")).toBeInTheDocument();
  });
});
