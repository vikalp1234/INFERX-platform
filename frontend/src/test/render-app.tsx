import { QueryClient } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { App } from "../app/App";
import type { InferxApi } from "../application/ports/inferx-api";

export function testQueryClient(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
}

export function renderApp(api: InferxApi, route = "/") {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <App api={api} queryClient={testQueryClient()} />
    </MemoryRouter>,
  );
}
