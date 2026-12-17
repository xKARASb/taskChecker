import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NewTaskPage } from "./NewTaskPage";
import { jsonResponse } from "../test/jsonResponse";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("NewTaskPage", () => {
  it("does not save until the required fields are filled", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(
      <MemoryRouter>
        <NewTaskPage />
      </MemoryRouter>,
    );

    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(screen.getByText("Введите название")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("creates a task and opens it", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(201, {
        id: "task-9",
        title: "Эластичность",
        text: "Найдите Ed",
        reference_solution: "Ed = 2",
        max_score: 8,
        guidelines: "Смотреть знак",
        version: 1,
        share_token: "tok",
        grading_mode: "exam",
        tolerance_abs: null,
        tolerance_rel: 0.01,
        ecf_policy: "zero",
        score_decimals: 1,
        created_at: "2026-12-17T10:00:00Z",
        updated_at: "2026-12-17T10:00:00Z",
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter initialEntries={["/teacher/tasks/new"]}>
        <Routes>
          <Route path="/teacher/tasks/new" element={<NewTaskPage />} />
          <Route path="/teacher/tasks/:id" element={<p>Карточка задания</p>} />
        </Routes>
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText("Название"), "Эластичность");
    await user.type(screen.getByLabelText("Условие"), "Найдите Ed");
    await user.type(screen.getByLabelText("Эталонное решение"), "Ed = 2");
    await user.type(screen.getByLabelText("Максимальный балл"), "8");
    await user.type(screen.getByLabelText("Методические указания"), "Смотреть знак");
    await user.selectOptions(screen.getByLabelText("Режим проверки"), "exam");
    await user.selectOptions(screen.getByLabelText("Перенос ошибки"), "zero");
    await user.clear(screen.getByLabelText("Абсолютный допуск"));
    await user.clear(screen.getByLabelText("Знаков после запятой"));
    await user.type(screen.getByLabelText("Знаков после запятой"), "1");
    await user.click(screen.getByRole("button", { name: "Сохранить" }));

    expect(await screen.findByText("Карточка задания")).toBeInTheDocument();
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toMatchObject({
      title: "Эластичность",
      text: "Найдите Ed",
      reference_solution: "Ed = 2",
      max_score: 8,
      guidelines: "Смотреть знак",
      grading_mode: "exam",
      tolerance_abs: null,
      tolerance_rel: 0.01,
      ecf_policy: "zero",
      score_decimals: 1,
    });
  });
});
