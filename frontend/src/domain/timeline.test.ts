import { describe, expect, it } from "vitest";
import { buildTimeline, visibleToken } from "./timeline";

describe("buildTimeline", () => {
  it("derives TTFT and decode intervals from offsets", () => {
    const t = buildTimeline([70_000_000, 95_000_000, 122_000_000], 130);
    expect(t.ttftMs).toBe(70);
    expect(t.totalMs).toBe(130);
    expect(t.segments.map((s) => [s.index, s.startMs, s.endMs, s.durationMs])).toEqual([
      [0, 0, 70, 70],
      [1, 70, 95, 25],
      [2, 95, 122, 27],
    ]);
    expect(t.decodeIntervalsMs).toEqual([25, 27]);
    expect(t.meanDecodeIntervalMs).toBe(26);
  });
  it("has no decode intervals for a single token", () => {
    const t = buildTimeline([50_000_000], 60);
    expect(t.ttftMs).toBe(50);
    expect(t.decodeIntervalsMs).toEqual([]);
    expect(t.meanDecodeIntervalMs).toBeNull();
  });
  it("returns nulls and empty arrays for no offsets", () => {
    expect(buildTimeline([], 100)).toEqual({ ttftMs: null, totalMs: null, segments: [], decodeIntervalsMs: [], meanDecodeIntervalMs: null });
  });
  it("accepts equal consecutive offsets and 1 ns spacing", () => {
    const t = buildTimeline([1_000_000_000, 1_000_000_001, 1_000_000_001], null);
    expect(t.decodeIntervalsMs[0]).toBeCloseTo(1e-6, 9);
    expect(t.decodeIntervalsMs[1]).toBe(0);
    expect(t.totalMs).toBeNull();
  });
  it("keeps precision for very large offsets", () => {
    const base = 4_000_000_000_000_000; // ~46 days in ns, still an exact double
    const t = buildTimeline([base, base + 3], null);
    expect(t.decodeIntervalsMs[0]).toBeCloseTo(3e-6, 9);
  });
  it("throws RangeError for non-monotonic, negative or non-finite offsets", () => {
    expect(() => buildTimeline([5, 4], null)).toThrow(RangeError);
    expect(() => buildTimeline([-1], null)).toThrow(RangeError);
    expect(() => buildTimeline([Number.NaN], null)).toThrow(RangeError);
  });
});

describe("visibleToken", () => {
  it("makes whitespace visible", () => {
    expect(visibleToken(" ")).toBe("·");
    expect(visibleToken(" the")).toBe("·the");
    expect(visibleToken("\n")).toBe("↵");
    expect(visibleToken("\t")).toBe("→");
  });
  it("escapes other control characters", () => {
    expect(visibleToken("\u0000")).toBe("\\u0000");
    expect(visibleToken("a\u001bb")).toBe("a\\u001bb");
  });
  it("keeps emoji and text, and marks the empty string", () => {
    expect(visibleToken("🌍")).toBe("🌍");
    expect(visibleToken("<img src=x onerror=alert(1)>")).toBe("<img·src=x·onerror=alert(1)>");
    expect(visibleToken("")).toBe("∅");
  });
});
