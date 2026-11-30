import { type ReactNode, createContext, useContext } from "react";
import type { InferxApi } from "./ports/inferx-api";

const ApiContext = createContext<InferxApi | null>(null);

export function ApiProvider({ api, children }: { api: InferxApi; children: ReactNode }) {
  return <ApiContext.Provider value={api}>{children}</ApiContext.Provider>;
}

export function useApi(): InferxApi {
  const api = useContext(ApiContext);
  if (api === null) throw new Error("useApi must be used inside <ApiProvider>");
  return api;
}
