import type { Classification, Lead } from "../types";

export function titleCase(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat().format(value);
}

export function formatPct(value: number | null | undefined, fractionDigits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${(value * 100).toFixed(fractionDigits)}%`;
}

export function formatMs(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (value < 1000) return `${value.toFixed(1)} ms`;
  return `${(value / 1000).toFixed(2)} s`;
}

export function formatBudget(lead: Pick<Lead, "budget_min" | "budget_max" | "budget_currency">): string {
  const { budget_min: min, budget_max: max, budget_currency: currency } = lead;
  if (min === null && max === null) return "Not confirmed";
  const cur = currency || "INR";
  const fmt = (value: number) =>
    new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(value);
  if (min !== null && max !== null && min !== max) return `${fmt(min)} – ${fmt(max)} ${cur}`;
  return `${fmt((min ?? max) ?? 0)} ${cur}`;
}

export function formatCost(value: number | null | undefined, engineMode?: string | null): string {
  if (engineMode && engineMode !== "live") return "0 (fallback)";
  if (value === null || value === undefined) return "Not configured";
  return `$${value.toFixed(6)}`;
}

export function confidencePct(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value * 100)}%`;
}

export function leadDisplayName(lead: Pick<Lead, "name" | "company" | "username" | "email" | "id"> | null | undefined): string {
  if (!lead) return "Unknown lead";
  return lead.name || lead.company || lead.username || lead.email || `Lead ${lead.id.slice(0, 8)}`;
}

export function sourceLabel(source: string | null | undefined): string {
  if (source === "website") return "Website form";
  if (source === "instagram") return "Instagram DM";
  return titleCase(source);
}

export function outcomeLabel(outcome: string | null | undefined): string {
  const map: Record<string, string> = {
    hot_consultation: "Hot consultation",
    warm_followup: "Warm follow-up",
    cold_nurture: "Cold nurture",
    human_review: "Human review",
    sensitive_handover: "Sensitive handover",
    opt_out_block: "Opt-out blocked",
    duplicate_linked: "Duplicate linked",
    duplicate_webhook: "Duplicate webhook",
    delivery_failed: "Delivery failed",
    failed: "Failed",
  };
  return (outcome && map[outcome]) || titleCase(outcome);
}

export function confidenceBandLabel(band: string | null | undefined): string {
  if (band === "high") return "High";
  if (band === "medium") return "Medium";
  if (band === "low") return "Low";
  return "Unknown";
}

export function isUnknown(value: unknown): boolean {
  return value === null || value === undefined || value === "" || (Array.isArray(value) && value.length === 0);
}

export function shortId(id: string | null | undefined): string {
  if (!id) return "—";
  return id.slice(0, 8);
}

export function classificationDescription(classification: Classification): string {
  switch (classification) {
    case "HOT":
      return "Evidence-backed ready buyer: 70–100 points.";
    case "WARM":
      return "Genuine interest with gaps: 40–69 points.";
    case "COLD":
      return "Low fit or low intent: 0–39 points.";
    case "SENSITIVE":
      return "Sensitive case escalated to a human, never auto-sold.";
    default:
      return "Not yet classified.";
  }
}

export function friendlyError(error: unknown): string {
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}
