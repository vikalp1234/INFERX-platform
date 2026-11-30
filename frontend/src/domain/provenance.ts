/** Where a number comes from. `measured` = observed by the backend adapter; `derived` =
 * computed from config/architecture (e.g. KV-cache estimate); `demo` = synthetic sample. */
export type Provenance = "measured" | "derived" | "demo";

export interface Metric {
  value: number | null;
  provenance: Provenance;
}
