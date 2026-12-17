import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "./AuthContext";
import { ProtectedRoute } from "./ProtectedRoute";

describe("ProtectedRoute", () => {
  it("sends an anonymous visitor to login", async () => {
    render(
      <MemoryRouter initialEntries={["/teacher"]}>
        <AuthProvider>
          <Routes>
            <Route element={<ProtectedRoute />}>
              <Route path="/teacher" element={<h1>Кабинет</h1>} />
            </Route>
            <Route path="/login" element={<h1>Вход</h1>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: "Вход" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Кабинет" })).not.toBeInTheDocument();
  });
});
