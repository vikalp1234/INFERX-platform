import { render, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { HttpInferxApi } from "../../adapters/http/http-inferx-api";
import { App } from "../../app/App";
import { BASE } from "../../test/msw-handlers";
import { testQueryClient } from "../../test/render-app";
import { server } from "../../test/server";

describe("a server that answered with a refusal", () => {
  it.each([
    [503, "persistence_unavailable", "The server's database is unavailable."],
    [429, "rate_limited", "Too many requests for this access key."],
  ])("%i %s is explained, not called unreachable", async (status, code, message) => {
    server.use(http.all(`${BASE}/*`, () => HttpResponse.json({ error: { code, message: "no", request_id: "r" } }, { status })));
    render(
      <MemoryRouter initialEntries={["/registry"]}>
        <App api={new HttpInferxApi(BASE)} queryClient={testQueryClient()} />
      </MemoryRouter>,
    );
    expect(await screen.findByText(message, { exact: false })).toBeInTheDocument();
    expect(screen.queryByText(/Backend unreachable/)).not.toBeInTheDocument();
  });
});
