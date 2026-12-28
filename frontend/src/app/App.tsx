import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import type { AccessKeyStore } from "../application/access-key";
import { ApiProvider } from "../application/api-context";
import type { InferxApi } from "../application/ports/inferx-api";
import { LastRunProvider } from "../application/last-run-context";
import { createQueryClient } from "../application/queries";
import { AccessKeyPanel } from "../presentation/layout/AccessKeyPanel";
import { AppShell } from "../presentation/layout/AppShell";
import { AppRoutes } from "./routes";

/** Providers, shell and routes. The caller supplies the router (BrowserRouter or MemoryRouter). */
export function App({ api, queryClient, accessKey }: { api: InferxApi; queryClient?: QueryClient; accessKey?: AccessKeyStore }) {
  const [client] = useState(() => queryClient ?? createQueryClient());
  return (
    <ApiProvider api={api}>
      <QueryClientProvider client={client}>
        <LastRunProvider>
          <AppShell>
            {accessKey && <AccessKeyPanel store={accessKey} />}
            <AppRoutes />
          </AppShell>
        </LastRunProvider>
      </QueryClientProvider>
    </ApiProvider>
  );
}
