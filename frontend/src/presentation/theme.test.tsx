import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StateBadge } from "./components/StateBadge";

const css = readFileSync(resolve(process.cwd(), "src/index.css"), "utf8");

function lum(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const f = (v: number) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  return 0.2126 * f(c[0]!) + 0.7152 * f(c[1]!) + 0.0722 * f(c[2]!);
}
function ratio(a: string, b: string): number {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
}
function token(name: string): string {
  const m = new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`).exec(css);
  if (!m) throw new Error(`token --${name} missing`);
  return m[1]!;
}

describe("theme", () => {
  it("exposes the model state for styling", () => {
    render(<StateBadge state="ready" />);
    expect(screen.getByText("Ready")).toHaveAttribute("data-state", "ready");
  });

  it("stops all motion under prefers-reduced-motion", () => {
    const block = /@media \(prefers-reduced-motion: reduce\)\s*{[\s\S]*?animation: none !important/.exec(css);
    expect(block).not.toBeNull();
  });

  it.each([
    ["fg", "bg"],
    ["fg", "surface"],
    ["muted", "bg"],
    ["muted", "surface"],
    ["accent", "bg"],
    ["accent", "surface"],
    ["warn-fg", "warn-bg"],
    ["err-fg", "err-bg"],
    ["ok-fg", "ok-bg"],
  ])("keeps %s on %s at WCAG AA (4.5:1)", (fg, bg) => {
    expect(ratio(token(fg), token(bg))).toBeGreaterThanOrEqual(4.5);
  });

  it("keeps control borders at 3:1 against the page background", () => {
    expect(ratio(token("border"), token("bg"))).toBeGreaterThanOrEqual(3);
  });
});
