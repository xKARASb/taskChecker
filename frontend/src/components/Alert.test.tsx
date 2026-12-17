import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Alert } from "./Alert";

describe("Alert", () => {
  it("exposes the message as an alert", () => {
    render(<Alert tone="error">Неверная почта или пароль</Alert>);
    expect(screen.getByRole("alert")).toHaveTextContent("Неверная почта или пароль");
  });
});
