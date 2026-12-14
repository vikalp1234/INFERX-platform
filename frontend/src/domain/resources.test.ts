import { describe, expect, it } from "vitest";
import { cpuText, formatMb } from "./resources";

describe("resource formatting", () => {
  it("formats megabytes with one decimal and a thousands separator", () => {
    expect(formatMb(0)).toBe("0.0 MB");
    expect(formatMb(1005.75)).toBe("1,005.8 MB");
    expect(formatMb(16384)).toBe("16,384.0 MB");
  });
  it("shows CPU as percent of one core and n/a for null, never 0", () => {
    expect(cpuText(105.5)).toBe("105.5 % of one core");
    expect(cpuText(0)).toBe("0.0 % of one core");
    expect(cpuText(null)).toBe("n/a");
    expect(cpuText(Number.NaN)).toBe("n/a");
  });
});
