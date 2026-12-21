import type { RegressionVerdict } from "./regression";

const VERDICT_TEXT: Record<RegressionVerdict, string> = {
  regression: "Regression",
  improvement: "Improvement",
  no_detectable_change: "No detectable change",
  insufficient_data: "Not enough data",
};

export const verdictText = (verdict: RegressionVerdict): string => VERDICT_TEXT[verdict];

/** A number for display, or an em dash when the API sent none. */
export function formatNumber(value: number | null, digits = 2): string {
  return value === null ? "—" : value.toFixed(digits);
}

export function formatPercent(value: number | null): string {
  return value === null ? "—" : `${value >= 0 ? "+" : ""}${value.toFixed(1)}%`;
}

export const MAX_HOURLY_PRICE = 1_000_000;

/** Client-side check before asking the API; returns a message or null when the input is usable. */
export function validateCostInput(price: string, currency: string): string | null {
  const value = Number(price);
  if (price.trim() === "" || !Number.isFinite(value) || value <= 0 || value > MAX_HOURLY_PRICE) {
    return `Enter an hourly price greater than 0 and at most ${MAX_HOURLY_PRICE.toLocaleString("en-US")}.`;
  }
  if (!/^[A-Z]{3}$/.test(currency)) return "Enter a currency as three capital letters, for example USD.";
  return null;
}

export function validateTolerance(text: string): string | null {
  const value = Number(text);
  if (text.trim() === "" || !Number.isFinite(value) || value < 0 || value > 100) {
    return "Tolerance must be a number from 0 to 100.";
  }
  return null;
}

export const BASELINE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
