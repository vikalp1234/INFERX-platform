import { type ReactNode, createContext, useContext, useMemo, useState } from "react";

interface LastRun {
  lastRunId: string | null;
  setLastRunId: (id: string | null) => void;
}

const LastRunContext = createContext<LastRun | null>(null);

/** Remembers the ID of the last live run in memory only (never persisted). */
export function LastRunProvider({ children }: { children: ReactNode }) {
  const [lastRunId, setLastRunId] = useState<string | null>(null);
  const value = useMemo(() => ({ lastRunId, setLastRunId }), [lastRunId]);
  return <LastRunContext.Provider value={value}>{children}</LastRunContext.Provider>;
}

export function useLastRun(): LastRun {
  const ctx = useContext(LastRunContext);
  if (ctx === null) throw new Error("useLastRun must be used inside <LastRunProvider>");
  return ctx;
}
