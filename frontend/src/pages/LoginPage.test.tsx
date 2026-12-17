import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { LoginPage } from "./LoginPage";

describe("LoginPage", () => {
  it("asks for an email before calling the server", async () => {
    render(
      <MemoryRouter>
        <AuthProvider>
          <Routes>
            <Route path="/" element={<LoginPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    await userEvent.click(screen.getByRole("button", { name: "Войти" }));
    expect(screen.getByText("Введите электронную почту")).toBeInTheDocument();
  });
});
