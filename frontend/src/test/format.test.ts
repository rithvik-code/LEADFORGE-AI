import { describe, expect, it } from "vitest";
import {
  confidenceBandLabel,
  confidencePct,
  formatBudget,
  formatCost,
  formatMs,
  formatPct,
  friendlyError,
  leadDisplayName,
  outcomeLabel,
  shortId,
  titleCase,
} from "../utils/format";

describe("format utilities", () => {
  it("formats percentages, latency and costs with explicit fallback handling", () => {
    expect(formatPct(0.8667)).toBe("86.7%");
    expect(formatPct(null)).toBe("—");
    expect(formatMs(42.25)).toBe("42.3 ms");
    expect(formatMs(1500)).toBe("1.50 s");
    expect(formatCost(0, "deterministic_fallback")).toBe("0 (fallback)");
    expect(formatCost(0.001234, "live")).toBe("$0.001234");
    expect(formatCost(null, "live")).toBe("Not configured");
  });

  it("labels unknown items instead of inventing values", () => {
    expect(titleCase("human_review")).toBe("Human Review");
    expect(titleCase(null)).toBe("—");
    expect(outcomeLabel("hot_consultation")).toBe("Hot consultation");
    expect(outcomeLabel("duplicate_linked")).toBe("Duplicate linked");
    expect(confidenceBandLabel("medium")).toBe("Medium");
    expect(confidencePct(0.784)).toBe("78%");
    expect(shortId("1234567890abcdef")).toBe("12345678");
  });

  it("formats budgets conservatively and keeps unknown budget explicit", () => {
    expect(formatBudget({ budget_min: null, budget_max: null, budget_currency: null })).toBe("Not confirmed");
    expect(formatBudget({ budget_min: 80000, budget_max: 80000, budget_currency: "INR" })).toContain("80,000");
    expect(formatBudget({ budget_min: 50000, budget_max: 90000, budget_currency: "INR" })).toContain("50,000 – 90,000 INR");
  });

  it("falls back through display identity fields", () => {
    expect(leadDisplayName(null)).toBe("Unknown lead");
    expect(leadDisplayName({ id: "abcdef1234567890", name: null, company: null, username: "rahul_tech", email: null })).toBe("rahul_tech");
    expect(leadDisplayName({ id: "abcdef1234567890", name: null, company: "TechNova", username: null, email: null })).toBe("TechNova");
    expect(friendlyError(new Error("Server unavailable"))).toBe("Server unavailable");
    expect(friendlyError("raw")).toBe("Something went wrong. Please try again.");
  });
});
