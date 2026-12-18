import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SUBMISSION_POLL_MS } from "../api/submissions";
import { formatPoints, StudentTaskPage } from "./StudentTaskPage";
import { submissionStorageKey } from "./studentSubmissionStorage";

const task = {
  id: "task-1",
  title: "Издержки",
  text: "Найдите MC.\nФирма выпускает Q.",
  max_score: 5,
  grading_mode: "practice",
  share_token: "share-1",
};

function jsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as Response;
}

function SwitchLink() {
  const navigate = useNavigate();
  return (
    <button type="button" onClick={() => navigate("/t/share-2")}>
      Другое задание
    </button>
  );
}

function renderPage(token = "share-1") {
  return render(
    <MemoryRouter initialEntries={[`/t/${token}`]}>
      <Routes>
        <Route
          path="/t/:shareToken"
          element={
            <>
              <StudentTaskPage />
              <SwitchLink />
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("formatPoints", () => {
  it("uses a Russian decimal comma", () => {
    expect(formatPoints(4.5)).toBe("4,5");
    expect(formatPoints(5)).toBe("5");
    expect(formatPoints(1500)).toBe("1 500");
    expect(formatPoints(-1.5)).toBe("−1,5");
  });
});

describe("StudentTaskPage", () => {
  it("shows the task, the score limit, and a formula hint", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(200, task)));
    renderPage();

    expect(await screen.findByRole("heading", { name: "Издержки" })).toBeInTheDocument();
    expect(screen.getByText(/Найдите MC/)).toBeInTheDocument();
    expect(screen.getByText("Максимальный балл: 5")).toBeInTheDocument();
    expect(screen.getByText(/формулы, подстановки и единицы/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Отправить" })).toBeEnabled();
  });

  it("explains a missing link", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(404, { detail: "Not found" })));
    renderPage();

    expect(await screen.findByRole("heading", { name: "Задание не найдено" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Отправить" })).not.toBeInTheDocument();
  });

  it("retries when the task cannot be loaded", async () => {
    const user = userEvent.setup();
    let fail = true;
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        if (fail) throw new TypeError("offline");
        return jsonResponse(200, task);
      }),
    );
    renderPage();

    expect(await screen.findByText("Нет связи с сервером")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Повторить" }));
    expect(await screen.findByRole("heading", { name: "Издержки" })).toBeInTheDocument();
  });

  it("asks for a name and a solution before sending", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, task));
    vi.stubGlobal("fetch", fetchMock);
    renderPage();
    await screen.findByRole("heading", { name: "Издержки" });

    await user.click(screen.getByRole("button", { name: "Отправить" }));

    expect(screen.getByText("Введите имя")).toBeInTheDocument();
    expect(screen.getByText("Введите решение")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("stores the receipt and shows the score, criteria, and feedback", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "POST") {
        return jsonResponse(202, { id: "sub-1", access_token: "gate", status: "queued" });
      }
      if (url.startsWith("/public/submissions/")) {
        return jsonResponse(200, {
          id: "sub-1",
          status: "done",
          score: 4.5,
          max_score: 5,
          feedback: "Верно найдены предельные издержки.",
          criteria: [{ title: "Предельные издержки", score: 4.5, max_score: 5, status: "partial" }],
        });
      }
      return jsonResponse(200, task);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPage();
    await screen.findByRole("heading", { name: "Издержки" });

    await user.type(screen.getByLabelText("Ваше имя"), "  Анна Иванова  ");
    await user.type(screen.getByLabelText("Решение"), "MC = 10 руб./шт.");
    await user.click(screen.getByRole("button", { name: "Отправить" }));

    expect(await screen.findByText("Проверено")).toBeInTheDocument();
    expect(screen.getByText("4,5")).toBeInTheDocument();
    expect(screen.getByText(/из 5/)).toBeInTheDocument();
    expect(screen.getByText("Предельные издержки")).toBeInTheDocument();
    expect(screen.getByText("4,5 / 5")).toBeInTheDocument();
    expect(screen.getByText("частично")).toBeInTheDocument();
    expect(screen.getByText("Верно найдены предельные издержки.")).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem(submissionStorageKey("share-1")) ?? "")).toEqual({
      id: "sub-1",
      access_token: "gate",
    });

    const post = fetchMock.mock.calls.find((call) => (call[1] as RequestInit | undefined)?.method === "POST");
    expect(post).toBeTruthy();
    expect(JSON.parse(String((post?.[1] as RequestInit).body))).toEqual({
      student_name: "Анна Иванова",
      text: "MC = 10 руб./шт.",
    });
  });

  it("polls until grading finishes", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    let reads = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (init?.method === "POST") {
          return jsonResponse(202, { id: "sub-1", access_token: "gate", status: "queued" });
        }
        if (url.startsWith("/public/submissions/")) {
          reads += 1;
          if (reads === 1) {
            return jsonResponse(200, {
              id: "sub-1",
              status: "queued",
              score: null,
              max_score: 5,
              feedback: null,
              criteria: null,
            });
          }
          return jsonResponse(200, {
            id: "sub-1",
            status: "processing",
            score: null,
            max_score: 5,
            feedback: null,
            criteria: null,
          });
        }
        return jsonResponse(200, task);
      }),
    );
    renderPage();
    await screen.findByRole("heading", { name: "Издержки" });
    await user.type(screen.getByLabelText("Ваше имя"), "Анна");
    await user.type(screen.getByLabelText("Решение"), "MC = 10");
    await user.click(screen.getByRole("button", { name: "Отправить" }));

    expect(await screen.findByText("Решение в очереди на проверку")).toBeInTheDocument();
    await waitFor(() => expect(reads).toBe(1));
    await vi.advanceTimersByTimeAsync(SUBMISSION_POLL_MS);
    expect(await screen.findByText("Проверяем решение…")).toBeInTheDocument();
    expect(reads).toBeGreaterThanOrEqual(2);
  });

  it("says the work is accepted while the rubric is still a draft", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === "POST") {
          return jsonResponse(202, { id: "sub-1", access_token: "gate", status: "queued" });
        }
        if (String(input).startsWith("/public/submissions/")) {
          return jsonResponse(200, {
            id: "sub-1",
            status: "queued",
            waiting_for_rubric: true,
            score: null,
            max_score: 5,
            feedback: null,
            criteria: null,
          });
        }
        return jsonResponse(200, task);
      }),
    );
    renderPage();
    await screen.findByRole("heading", { name: "Издержки" });
    await user.type(screen.getByLabelText("Ваше имя"), "Анна");
    await user.type(screen.getByLabelText("Решение"), "MC = 10");
    await user.click(screen.getByRole("button", { name: "Отправить" }));

    expect(await screen.findByText("Работа принята, ожидает проверки")).toBeInTheDocument();
    expect(screen.queryByText("Решение в очереди на проверку")).not.toBeInTheDocument();
  });

  it("says when the solution was sent for manual review", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === "POST") {
          return jsonResponse(202, { id: "sub-1", access_token: "gate", status: "queued" });
        }
        if (String(_input).startsWith("/public/submissions/")) {
          return jsonResponse(200, {
            id: "sub-1",
            status: "needs_manual_review",
            score: null,
            max_score: 5,
            feedback: null,
            criteria: null,
          });
        }
        return jsonResponse(200, task);
      }),
    );
    renderPage();
    await screen.findByRole("heading", { name: "Издержки" });
    await user.type(screen.getByLabelText("Ваше имя"), "Анна");
    await user.type(screen.getByLabelText("Решение"), "Не успела дописать");
    await user.click(screen.getByRole("button", { name: "Отправить" }));

    expect(await screen.findByText(/отправлено на ручную проверку/)).toBeInTheDocument();
    expect(screen.queryByText("Проверено")).not.toBeInTheDocument();
  });

  it("shows an error when grading fails and keeps the form", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === "POST") {
          return jsonResponse(202, { id: "sub-1", access_token: "gate", status: "queued" });
        }
        if (String(input).startsWith("/public/submissions/")) {
          return jsonResponse(200, {
            id: "sub-1",
            status: "failed",
            score: null,
            max_score: 5,
            feedback: null,
            criteria: null,
          });
        }
        return jsonResponse(200, task);
      }),
    );
    renderPage();
    await screen.findByRole("heading", { name: "Издержки" });
    await user.type(screen.getByLabelText("Ваше имя"), "Анна");
    await user.type(screen.getByLabelText("Решение"), "MC = 10");
    await user.click(screen.getByRole("button", { name: "Отправить" }));

    expect(await screen.findByText(/Не удалось проверить решение/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Отправить заново" })).toBeEnabled();
  });

  it("restores a saved submission without posting again", async () => {
    localStorage.setItem(submissionStorageKey("share-1"), JSON.stringify({ id: "sub-9", access_token: "saved" }));
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") throw new Error("unexpected post");
      const url = String(input);
      if (url.startsWith("/public/submissions/")) {
        return jsonResponse(200, {
          id: "sub-9",
          status: "done",
          score: 3,
          max_score: 5,
          feedback: "Проверьте единицы.",
          criteria: [{ title: "Единицы", score: 3, max_score: 5, status: "methodologically_correct" }],
        });
      }
      return jsonResponse(200, task);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    expect(await screen.findByText("Проверьте единицы.")).toBeInTheDocument();
    expect(screen.getByText("метод верный")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Отправить заново" })).toBeInTheDocument();
    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(urls).toContain("/public/submissions/sub-9?access_token=saved");
  });

  it("replaces the stored receipt when the student submits again", async () => {
    const user = userEvent.setup();
    localStorage.setItem(submissionStorageKey("share-1"), JSON.stringify({ id: "sub-9", access_token: "saved" }));
    let posts = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (init?.method === "POST") {
          posts += 1;
          return jsonResponse(202, { id: "sub-2", access_token: "next", status: "queued" });
        }
        if (url.startsWith("/public/submissions/sub-2")) {
          return jsonResponse(200, {
            id: "sub-2",
            status: "done",
            score: 5,
            max_score: 5,
            feedback: "Второй ответ засчитан.",
            criteria: null,
          });
        }
        if (url.startsWith("/public/submissions/")) {
          return jsonResponse(200, {
            id: "sub-9",
            status: "done",
            score: 1,
            max_score: 5,
            feedback: "Первый ответ.",
            criteria: null,
          });
        }
        return jsonResponse(200, task);
      }),
    );
    renderPage();
    expect(await screen.findByText("Первый ответ.")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Ваше имя"), "Борис");
    await user.type(screen.getByLabelText("Решение"), "MC = 12 руб.");
    await user.click(screen.getByRole("button", { name: "Отправить заново" }));

    expect(await screen.findByText("Второй ответ засчитан.")).toBeInTheDocument();
    expect(posts).toBe(1);
    expect(JSON.parse(localStorage.getItem(submissionStorageKey("share-1")) ?? "")).toEqual({
      id: "sub-2",
      access_token: "next",
    });
  });

  it("drops a receipt the server no longer accepts", async () => {
    localStorage.setItem(submissionStorageKey("share-1"), JSON.stringify({ id: "gone", access_token: "old" }));
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        if (String(input).startsWith("/public/submissions/")) return jsonResponse(404, { detail: "missing" });
        return jsonResponse(200, task);
      }),
    );
    renderPage();

    expect(await screen.findByText(/больше недоступен/)).toBeInTheDocument();
    await waitFor(() => {
      expect(localStorage.getItem(submissionStorageKey("share-1"))).toBeNull();
    });
  });

  it("reads the receipt saved for the open link", async () => {
    const user = userEvent.setup();
    localStorage.setItem(submissionStorageKey("share-1"), JSON.stringify({ id: "sub-a", access_token: "a" }));
    localStorage.setItem(submissionStorageKey("share-2"), JSON.stringify({ id: "sub-b", access_token: "b" }));
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/public/submissions/sub-b")) {
          return jsonResponse(200, {
            id: "sub-b",
            status: "done",
            score: 2,
            max_score: 8,
            feedback: "Второе задание.",
            criteria: null,
          });
        }
        if (url.includes("/public/submissions/")) {
          return jsonResponse(200, {
            id: "sub-a",
            status: "done",
            score: 1,
            max_score: 5,
            feedback: "Первое задание.",
            criteria: null,
          });
        }
        if (url.includes("share-2")) {
          return jsonResponse(200, {
            ...task,
            title: "Спрос",
            text: "Найдите Q.",
            max_score: 8,
            share_token: "share-2",
          });
        }
        return jsonResponse(200, task);
      }),
    );
    renderPage();

    expect(await screen.findByText("Первое задание.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Другое задание" }));
    expect(await screen.findByRole("heading", { name: "Спрос" })).toBeInTheDocument();
    expect(await screen.findByText("Второе задание.")).toBeInTheDocument();
    expect(screen.queryByText("Первое задание.")).not.toBeInTheDocument();
  });

  it("ignores a broken saved receipt", async () => {
    localStorage.setItem(submissionStorageKey("share-1"), "{");
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, task));
    vi.stubGlobal("fetch", fetchMock);
    renderPage();

    expect(await screen.findByRole("button", { name: "Отправить" })).toBeInTheDocument();
    expect(screen.queryByText("Загружаем результат")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
