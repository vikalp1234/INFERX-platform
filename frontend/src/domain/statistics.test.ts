import { describe, expect, it } from "vitest";
import { MIN_SAMPLES, PERCENTILE_METHOD, outlierCount, percentile, percentileResults } from "./statistics";

const seq = (n: number) => Array.from({ length: n }, (_, i) => i + 1);

describe("statistics (same golden vectors as the backend)", () => {
  it("has the exact method string and minimums", () => {
    expect(PERCENTILE_METHOD).toBe("linear interpolation between order statistics (type 7)");
    expect(MIN_SAMPLES).toEqual({ p50: 5, p95: 20, p99: 100 });
  });
  it.each([
    [0, 1],
    [0.5, 5.5],
    [0.95, 9.55],
    [0.99, 9.91],
    [1, 10],
  ])("type 7 percentile of 1..10 at %f", (p, expected) => {
    expect(percentile(seq(10), p)).toBeCloseTo(expected, 10);
  });
  it("handles a single value and odd medians, and rejects bad input", () => {
    expect(percentile([7], 0.5)).toBe(7);
    expect(percentile(seq(5), 0.5)).toBe(3);
    expect(() => percentile([], 0.5)).toThrow(RangeError);
    expect(() => percentile(seq(3), 1.1)).toThrow(RangeError);
  });
  it.each([
    ["p50", 5],
    ["p95", 20],
    ["p99", 100],
  ] as const)("%s: never a value below %i samples, always one at or above", (key, minimum) => {
    const below = percentileResults(seq(minimum - 1))[key];
    expect(below).toEqual({ value: null, n: minimum - 1, requiredN: minimum, reason: "insufficient_samples" });
    expect(percentileResults(seq(minimum))[key].value).not.toBeNull();
    expect(percentileResults(seq(minimum + 50))[key].value).not.toBeNull();
  });
  it("ignores nulls, sorts internally, and handles all-equal and empty", () => {
    const r = percentileResults([...Array<null>(10).fill(null), ...seq(15)]);
    expect(r.p50.n).toBe(15);
    expect(r.p95.value).toBeNull();
    expect(percentileResults(seq(30).reverse())).toEqual(percentileResults(seq(30)));
    expect(percentileResults(Array(120).fill(4.2)).p99.value).toBe(4.2);
    expect(percentileResults([]).p50).toEqual({ value: null, n: 0, requiredN: 5, reason: "insufficient_samples" });
  });
  it("does not overflow on extreme magnitudes", () => {
    expect(percentile([-1e308, 1e308], 0.5)).toBe(0);
    expect(Number.isFinite(percentileResults([1e308, 1e308, 1e308, 1e308, 1e308]).p50.value as number)).toBe(true);
  });
  it("counts outliers only from 8 samples and never removes them", () => {
    expect(outlierCount(seq(7))).toBeNull();
    expect(outlierCount([...Array(9).fill(10), 1000])).toBe(1);
    expect(outlierCount(seq(20))).toBe(0);
  });
});
