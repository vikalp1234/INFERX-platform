export interface AppConfig {
  demo: boolean;
  apiBaseUrl: string;
}

/** Reads only the two allowed, non-secret variables; everything else is ignored. */
export function loadConfig(env: Readonly<Record<string, unknown>>): AppConfig {
  const base = typeof env["VITE_API_BASE_URL"] === "string" ? env["VITE_API_BASE_URL"] : "";
  return {
    demo: env["VITE_DEMO_MODE"] === "true",
    apiBaseUrl: base.replace(/\/+$/, ""),
  };
}
