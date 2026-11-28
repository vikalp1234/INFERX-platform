import type { Metric } from "./provenance";

const NA = "n/a";

function digitsFor(abs: number): number {
  if (abs < 10) return 2;
  if (abs < 100) return 1;
  return 0;
}

/** Null or non-finite metrics render as "n/a", never as 0. */
export function formatMetric(metric: Metric, unit: string): string {
  const { value } = metric;
  if (value === null || !Number.isFinite(value)) return NA;
  if (value === 0) return `0 ${unit}`;
  const digits = digitsFor(Math.abs(value));
  const text = new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
  return `${text} ${unit}`;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KiB", "MiB", "GiB", "TiB"];
  let value = bytes;
  let i = -1;
  do {
    value /= 1024;
    i += 1;
  } while (value >= 1024 && i < units.length - 1);
  return `${value.toFixed(1)} ${units[i]}`;
}

export function formatDateTime(date: Date): string {
  if (Number.isNaN(date.getTime())) return NA;
  return `${date.toISOString().slice(0, 19).replace("T", " ")} UTC`;
}

/** Min and max of the finite values, or null when there are none. */
export function rangeOf(values: ReadonlyArray<number | null>): { min: number; max: number } | null {
  const finite = values.filter((v): v is number => v !== null && Number.isFinite(v));
  if (finite.length === 0) return null;
  return { min: Math.min(...finite), max: Math.max(...finite) };
}
