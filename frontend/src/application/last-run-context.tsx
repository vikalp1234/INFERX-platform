import { type ReactNode, createContext, useContext, useMemo, useState } from "react";
import type { Metric } from "../domain/provenance";

interface LastRun {
  lastRunId: string | null;
  /** The KV-cache estimate reported when that run finished (not stored by the backend for past runs). */
  lastKvBytes: Metric | null;
  setLastRun: (id: string | null, kvBytes?: Metric | null) => void;
}

const LastRunContext = createContext<LastRun | null>(null);

/** Remembers the last live run in memory only (never persisted). */
export function LastRunProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<{ id: string | null; kv: Metric | null }>({ id: null, kv: null });
  const value = useMemo<LastRun>(
    () => ({ lastRunId: state.id, lastKvBytes: state.kv, setLastRun: (id, kv = null) => setState({ id, kv }) }),
    [state],
  );
  return <LastRunContext.Provider value={value}>{children}</LastRunContext.Provider>;
}

export function useLastRun(): LastRun {
  const ctx = useContext(LastRunContext);
  if (ctx === null) throw new Error("useLastRun must be used inside <LastRunProvider>");
  return ctx;
}
