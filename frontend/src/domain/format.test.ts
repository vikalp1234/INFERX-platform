import { describe, expect, it } from "vitest";
import { formatBytes, formatDateTime, formatMetric } from "./format";

describe("formatMetric", () => {
  it("renders null as n/a, never zero", () => {
    expect(formatMetric({ value: null, provenance: "measured" }, "ms")).toBe("n/a");
  });
  it("keeps a real zero as zero", () => {
    expect(formatMetric({ value: 0, provenance: "measured" }, "ms")).toBe("0 ms");
  });
  it.each([
    [0.1234, "0.12 ms"],
    [9.876, "9.88 ms"],
    [76.74, "76.7 ms"],
    [469.72, "470 ms"],
    [12345.6, "12,346 ms"],
  ])("formats %s", (value, expected) => {
    expect(formatMetric({ value, provenance: "measured" }, "ms")).toBe(expected);
  });
  it("renders non-finite numbers as n/a", () => {
    expect(formatMetric({ value: Number.NaN, provenance: "measured" }, "ms")).toBe("n/a");
    expect(formatMetric({ value: Number.POSITIVE_INFINITY, provenance: "measured" }, "tok/s")).toBe("n/a");
  });
  it("supports unit-less values", () => {
    expect(formatMetric({ value: 38.3, provenance: "measured" }, "tok/s")).toBe("38.3 tok/s");
  });
});

describe("formatBytes", () => {
  it.each([
    [0, "0 B"],
    [1023, "1023 B"],
    [1536, "1.5 KiB"],
    [5 * 1024 * 1024, "5.0 MiB"],
    [3 * 1024 ** 3, "3.0 GiB"],
  ])("formats %s", (n, expected) => expect(formatBytes(n)).toBe(expected));
});

describe("formatDateTime", () => {
  it("formats in UTC deterministically", () => {
    expect(formatDateTime(new Date("2026-11-28T12:00:05.999Z"))).toBe("2026-11-28 12:00:05 UTC");
  });
  it("returns n/a for an invalid date", () => {
    expect(formatDateTime(new Date("nope"))).toBe("n/a");
  });
});

describe("rangeOf", () => {
  it("ignores null and non-finite values", async () => {
    const { rangeOf } = await import("./format");
    expect(rangeOf([3, null, 1, Number.NaN, 2])).toEqual({ min: 1, max: 3 });
    expect(rangeOf([null])).toBeNull();
    expect(rangeOf([])).toBeNull();
  });
});
