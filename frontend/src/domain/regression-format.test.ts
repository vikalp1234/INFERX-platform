import { describe, expect, it } from "vitest";
import { BASELINE_NAME, formatNumber, formatPercent, validateCostInput, validateTolerance, verdictText } from "./regression-format";

describe("regression format", () => {
  it("maps every verdict to its text", () => {
    expect(verdictText("regression")).toBe("Regression");
    expect(verdictText("improvement")).toBe("Improvement");
    expect(verdictText("no_detectable_change")).toBe("No detectable change");
    expect(verdictText("insufficient_data")).toBe("Not enough data");
  });

  it("shows a dash for missing numbers and signs percents", () => {
    expect(formatNumber(null)).toBe("—");
    expect(formatNumber(1.234)).toBe("1.23");
    expect(formatPercent(null)).toBe("—");
    expect(formatPercent(12.34)).toBe("+12.3%");
    expect(formatPercent(-4)).toBe("-4.0%");
  });

  it("checks price and currency before asking the API", () => {
    expect(validateCostInput("3.6", "USD")).toBeNull();
    for (const price of ["", "0", "-1", "abc", "1000001", "NaN", "Infinity"]) expect(validateCostInput(price, "USD")).not.toBeNull();
    for (const currency of ["usd", "US", "USDX", "", "U$D"]) expect(validateCostInput("1", currency)).not.toBeNull();
  });

  it("checks the tolerance range", () => {
    for (const ok of ["0", "5", "100", "2.5"]) expect(validateTolerance(ok)).toBeNull();
    for (const bad of ["", "-1", "101", "x", "NaN"]) expect(validateTolerance(bad)).not.toBeNull();
  });

  it("matches the API's baseline name rule", () => {
    for (const ok of ["main", "a.b-c_d", "x".repeat(64)]) expect(BASELINE_NAME.test(ok)).toBe(true);
    for (const bad of ["", "-x", "a b", "x".repeat(65), "../x"]) expect(BASELINE_NAME.test(bad)).toBe(false);
  });
});
