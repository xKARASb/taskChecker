import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TeacherDashboardPage } from "./TeacherDashboardPage";
import { jsonResponse } from "../test/jsonResponse";

const task = {
  id: "task-1",
  title: "Издержки фирмы",
  text: "Условие",
  reference_solution: "Эталон",
  max_score: 5,
  guidelines: null,
  version: 1,
  share_token: "share-token",
  grading_mode: "practice",
  tolerance_abs: 0.01,
  tolerance_rel: 0.01,
  ecf_policy: "full_score",
  score_decimals: 2,
  created_at: "2026-12-17T10:00:00Z",
  updated_at: "2026-12-17T10:00:00Z",
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("TeacherDashboardPage", () => {
  it("lists tasks and copies the student share link", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(200, [task])));

    render(
      <MemoryRouter>
        <TeacherDashboardPage />
      </MemoryRouter>,
    );

    expect(await screen.findByRole("link", { name: "Издержки фирмы" })).toHaveAttribute(
      "href",
      "/teacher/tasks/task-1",
    );
    const share = screen.getByRole("link", { name: "/t/share-token" });
    expect(share).toHaveAttribute("href", "/t/share-token");

    await userEvent.click(screen.getByRole("button", { name: "Копировать ссылку /t/share-token" }));
    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/t/share-token`);
    expect(await screen.findByText("Ссылка скопирована")).toBeInTheDocument();
  });
});
