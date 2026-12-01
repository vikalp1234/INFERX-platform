export interface TimelineSegment {
  index: number;
  startMs: number;
  endMs: number;
  durationMs: number;
}

export interface RunTimeline {
  ttftMs: number | null;
  totalMs: number | null;
  /** Segment i is the interval before token i; segment 0 is the time to first token. */
  segments: TimelineSegment[];
  decodeIntervalsMs: number[];
  meanDecodeIntervalMs: number | null;
}

const NS_PER_MS = 1e6;

/** Offsets are nanoseconds after the request start and must be finite, non-negative and
 * non-decreasing; anything else throws RangeError (the data would be corrupt). */
export function buildTimeline(offsetsNs: readonly number[], totalMs: number | null): RunTimeline {
  if (offsetsNs.length === 0) {
    return { ttftMs: null, totalMs: null, segments: [], decodeIntervalsMs: [], meanDecodeIntervalMs: null };
  }
  let previous = 0;
  const segments: TimelineSegment[] = offsetsNs.map((offset, index) => {
    if (!Number.isFinite(offset) || offset < 0 || offset < previous) {
      throw new RangeError(`token offset ${index} is not a non-decreasing, non-negative number`);
    }
    const startNs = index === 0 ? 0 : previous;
    previous = offset;
    return { index, startMs: startNs / NS_PER_MS, endMs: offset / NS_PER_MS, durationMs: (offset - startNs) / NS_PER_MS };
  });
  const decodeIntervalsMs = segments.slice(1).map((s) => s.durationMs);
  const mean = decodeIntervalsMs.length === 0 ? null : decodeIntervalsMs.reduce((a, b) => a + b, 0) / decodeIntervalsMs.length;
  return { ttftMs: segments[0]!.endMs, totalMs, segments, decodeIntervalsMs, meanDecodeIntervalMs: mean };
}

/** Makes whitespace and control characters visible so a token never looks empty. */
export function visibleToken(text: string): string {
  if (text === "") return "∅";
  let out = "";
  for (const ch of text) {
    const code = ch.codePointAt(0)!;
    if (ch === " ") out += "·";
    else if (ch === "\n") out += "↵";
    else if (ch === "\t") out += "→";
    else if (code < 0x20 || (code >= 0x7f && code <= 0x9f)) out += `\\u${code.toString(16).padStart(4, "0")}`;
    else out += ch;
  }
  return out;
}
