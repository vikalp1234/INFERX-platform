import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { DemoInferxApi } from "../../adapters/demo/demo-inferx-api";
import { HttpInferxApi } from "../../adapters/http/http-inferx-api";
import { BASE, okHandlers } from "../../test/msw-handlers";
import { makeApi } from "../../test/fake-api";
import { renderApp } from "../../test/render-app";
import { server } from "../../test/server";

const BANNER = /Demo mode — sample data, not measurements/;

describe("demo and live banners", () => {
  it.each(["/", "/registry", "/nope"])("shows the demo banner on %s in demo mode", async (route) => {
    renderApp(new DemoInferxApi(), route);
    expect(await screen.findByText(BANNER)).toBeInTheDocument();
  });

  it("shows no demo banner in live mode", async () => {
    server.use(...okHandlers);
    renderApp(new HttpInferxApi(BASE));
    await screen.findByRole("main");
    expect(screen.queryByText(BANNER)).not.toBeInTheDocument();
  });

  it.each([
    ["HTTP 500", () => HttpResponse.json({ error: { code: "internal_error", message: "internal error", request_id: "r" } }, { status: 500 })],
    ["network error", () => HttpResponse.error()],
  ])("live mode with a failing backend (%s) shows the unreachable alert and no demo content", async (_name, respond) => {
    server.use(http.get(`${BASE}/v1/model`, respond), http.get(`${BASE}/v1/runs`, respond));
    renderApp(new HttpInferxApi(BASE));
    // Several alerts can appear (the runs list reports its own error); wait for the status one by text
    // instead of taking whichever alert renders first.
    expect(await screen.findByText(/Backend unreachable/, {}, { timeout: 5000 })).toHaveAttribute("role", "alert");
    expect(screen.queryByText(BANNER)).not.toBeInTheDocument();
    expect(screen.queryByText(/demo/i)).not.toBeInTheDocument();
  });

  it("demo mode never shows the unreachable alert", async () => {
    renderApp(new DemoInferxApi());
    await screen.findByText(BANNER);
    expect(screen.queryByText(/Backend unreachable/)).not.toBeInTheDocument();
  });
});

describe("navigation and landmarks", () => {
  it("has exactly the real pages so far and marks the current one", async () => {
    renderApp(makeApi(), "/registry");
    const nav = screen.getByRole("navigation", { name: /main/i });
    const links = Array.from(nav.querySelectorAll("a"));
    expect(links.map((a) => a.textContent)).toEqual(["Overview", "Playground", "Visualizer", "Benchmarks", "Evaluation", "Observability", "Experiments", "Model registry"]);
    expect(screen.getByRole("link", { name: "Model registry" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute("aria-current");
    await screen.findByRole("main");
  });

  it("lets the nav wrap on narrow screens (six links overflowed 375 px when it could not)", async () => {
    renderApp(makeApi());
    const list = screen.getByRole("navigation", { name: /main/i }).querySelector("ul");
    expect(list).toHaveClass("flex-wrap");
    await screen.findByRole("main");
  });

  it("keeps scroll containers positioned so visually hidden text cannot widen the page (375 px)", async () => {
    for (const route of ["/", "/benchmarks"]) {
      const { container, unmount } = renderApp(new DemoInferxApi(), route);
      await screen.findByRole("table");
      const wrappers = Array.from(container.querySelectorAll(".overflow-x-auto"));
      expect(wrappers.length).toBeGreaterThan(0);
      for (const w of wrappers) expect(w).toHaveClass("relative");
      unmount();
    }
  });

  it("links are keyboard focusable in order", async () => {
    const user = userEvent.setup();
    renderApp(makeApi());
    await user.tab(); // skip link
    expect(screen.getByRole("link", { name: /skip to main content/i })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Overview" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Playground" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Visualizer" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Benchmarks" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Evaluation" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Observability" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Experiments" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Model registry" })).toHaveFocus();
  });

  it("skip link moves focus to main", async () => {
    const user = userEvent.setup();
    renderApp(makeApi());
    await user.click(screen.getByRole("link", { name: /skip to main content/i }));
    expect(screen.getByRole("main")).toHaveFocus();
  });

  it("unknown routes show a not-found page with a link home", async () => {
    renderApp(makeApi(), "/does-not-exist");
    expect(await screen.findByRole("heading", { name: /page not found/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /back to overview/i })).toHaveAttribute("href", "/");
    await waitFor(() => expect(screen.getByRole("main")).toBeInTheDocument());
  });
});
