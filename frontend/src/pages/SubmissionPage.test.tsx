import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SubmissionPage } from "./SubmissionPage";
import { jsonResponse } from "../test/jsonResponse";

vi.mock("./polling", async () => {
  const actual = await vi.importActual<typeof import("./polling")>("./polling");
  return { ...actual, POLL_INTERVAL_MS: 20 };
});

const done = {
  id: "sub-1",
  student_name: "Анна Иванова",
  text: "MC равен 10, потому что TC вырос на 10.",
  status: "done",
  created_at: "2026-12-17T12:00:00Z",
  score: 3,
  max_score: 5,
  needs_manual_review: true,
  feedback: "Проверьте производную издержек.",
  report: {
    final_score: 3,
    max_score: 5,
    needs_manual_review: true,
    spoiler_included: false,
    breakdown: [
      {
        checkpoint_id: "tc",
        title: "Общие издержки",
        score: 0,
        max_score: 2,
        status: "incorrect",
        cascade: false,
      },
      {
        checkpoint_id: "mc",
        title: "Предельные издержки",
        score: 3,
        max_score: 3,
        status: "methodologically_correct",
        cascade: true,
        cascade_from: ["tc"],
        quote: "MC равен 10",
        justification: "Метод применён к своей TC.",
      },
    ],
    feedback: [
      {
        checkpoint_id: "mc",
        what_is_right: "Верно объясняет прирост.",
        error_kind: "arithmetic",
        where: "шаг MC",
        review_topic: "предельные издержки",
      },
    ],
  },
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("SubmissionPage", () => {
  it("shows the breakdown, cascade flag, quote, feedback, and manual-review badge", async () => {
    let calls = 0;
    let releaseDone: (response: Response) => void = () => {};
    const doneGate = new Promise<Response>((resolve) => {
      releaseDone = resolve;
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        calls += 1;
        if (calls === 1) {
          return jsonResponse(200, {
            ...done,
            status: "processing",
            score: null,
            report: null,
            feedback: null,
            needs_manual_review: false,
          });
        }
        return doneGate;
      }),
    );

    render(
      <MemoryRouter initialEntries={["/teacher/tasks/task-1/submissions/sub-1"]}>
        <Routes>
          <Route path="/teacher/tasks/:id/submissions/:submissionId" element={<SubmissionPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByText("Проверяем решение")).toBeInTheDocument();
    releaseDone(jsonResponse(200, done));
    expect(await screen.findByText("Каскадная ошибка ← tc")).toBeInTheDocument();
    expect(screen.getByText("MC равен 10")).toBeInTheDocument();
    expect(screen.getByText("Метод применён к своей TC.")).toBeInTheDocument();
    expect(screen.getByText("Метод верный")).toBeInTheDocument();
    expect(screen.getByText("Нужна ручная проверка")).toBeInTheDocument();
    expect(screen.getByText("Проверьте производную издержек.")).toBeInTheDocument();
    expect(screen.getByText("Повторить: предельные издержки")).toBeInTheDocument();
    expect(screen.getByText("Ошибка: Арифметика")).toBeInTheDocument();
    expect(calls).toBeGreaterThan(1);
  });

  it("posts a regrade", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).endsWith("/regrade")) return jsonResponse(init?.method === "POST" ? 202 : 405, {});
      return jsonResponse(200, done);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter initialEntries={["/teacher/tasks/task-1/submissions/sub-1"]}>
        <Routes>
          <Route path="/teacher/tasks/:id/submissions/:submissionId" element={<SubmissionPage />} />
        </Routes>
      </MemoryRouter>,
    );

    await user.click(await screen.findByRole("button", { name: "Перепроверить" }));
    await waitFor(() => {
      const regrade = fetchMock.mock.calls.find((call) => String(call[0]).endsWith("/regrade"));
      expect(regrade?.[1]).toMatchObject({ method: "POST" });
    });
  });
});