import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeApi } from "./fake-api";
import { renderApp } from "./render-app";

describe("App", () => {
  it("renders a main landmark", () => {
    renderApp(makeApi());
    expect(screen.getByRole("main")).toBeInTheDocument();
  });
});
