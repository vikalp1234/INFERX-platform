/** Resource readings of the server machine. Framework-free types and formatting. */

export interface SystemResources {
  takenAt: Date;
  /** Percent of one core; can exceed 100 with several busy threads. */
  processCpuPercent: number;
  processRssMb: number;
  processThreads: number;
  cpuCount: number;
  systemCpuPercent: number;
  ramTotalMb: number;
  ramAvailableMb: number;
  gpu: "not captured";
  note: string;
  source: "live" | "demo";
}

export const RESOURCE_INTERPRETATION =
  "Process CPU is percent of one core and can exceed 100; memory is the server process including the loaded model.";

const MB_FORMAT = new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

export function formatMb(mb: number): string {
  return `${MB_FORMAT.format(mb)} MB`;
}

/** CPU of the server process as percent of one core; missing values are "n/a", never 0. */
export function cpuText(percent: number | null): string {
  if (percent === null || !Number.isFinite(percent)) return "n/a";
  return `${MB_FORMAT.format(percent)} % of one core`;
}
