import type { IdentityEdge, IdentityNode } from "../types";

export interface PositionedNode extends IdentityNode {
  x: number;
  y: number;
}

const TYPE_ORDER = ["lead", "person", "company", "email", "phone", "instagram", "enquiry", "interaction"];

export const NODE_COLORS: Record<string, string> = {
  lead: "#a78bfa",
  person: "#22d3ee",
  company: "#f59e0b",
  email: "#34d399",
  phone: "#fb7185",
  instagram: "#f472b6",
  enquiry: "#60a5fa",
  interaction: "#94a3b8",
};

export const RELATION_LABELS: Record<string, string> = {
  SAME_EMAIL: "Same email",
  SAME_PHONE: "Same phone",
  SAME_PLATFORM_ID: "Same platform ID",
  POSSIBLE_NAME_MATCH: "Possible name match",
  POSSIBLE_COMPANY_MATCH: "Possible company match",
  SAME_CONTACT_CONTEXT: "Same contact context",
};

/** Deterministic radial layout: identity entities in the centre ring, attributes and events outside. */
export function layoutGraph(nodes: IdentityNode[], width = 720, height = 520): { nodes: PositionedNode[]; width: number; height: number } {
  const cx = width / 2;
  const cy = height / 2;
  const inner = ["lead", "person", "company", "instagram"];
  const outer = TYPE_ORDER.filter((t) => !inner.includes(t));
  const positioned: PositionedNode[] = [];
  for (const type of TYPE_ORDER) {
    const group = nodes.filter((n) => n.type === type);
    if (!group.length) continue;
    const isInner = inner.includes(type);
    const radius = isInner ? Math.min(width, height) * 0.24 : Math.min(width, height) * 0.44;
    const allOuter = [...outer.flatMap((t) => nodes.filter((n) => n.type === t))];
    const offsetBase = isInner ? 0 : allOuter.length ? (Math.PI / 2) * 0 : 0;
    const denominator = isInner ? group.length : allOuter.length;
    const start = isInner ? 0 : allOuter.findIndex((n) => n.id === group[0].id);
    group.forEach((node, index) => {
      const slot = isInner ? index : start + index;
      const angle = offsetBase + (slot / Math.max(1, denominator)) * Math.PI * 2;
      positioned.push({ ...node, x: cx + radius * Math.cos(angle), y: cy + radius * Math.sin(angle) });
    });
  }
  return { nodes: positioned, width, height };
}

/** Resolve endpoints of an edge against positioned nodes; unknown endpoints are dropped. */
export function edgeGeometry(edge: IdentityEdge, positions: Record<string, PositionedNode>) {
  const source = positions[edge.source];
  const target = positions[edge.target];
  if (!source || !target) return null;
  const dx = target.x - source.x;
  const dy = target.y - source.y;
  const length = Math.max(1, Math.hypot(dx, dy));
  const trim = 22;
  return {
    x1: source.x + (dx / length) * trim,
    y1: source.y + (dy / length) * trim,
    x2: target.x - (dx / length) * trim,
    y2: target.y - (dy / length) * trim,
  };
}

export function riskClasses(level: string | null | undefined): string {
  switch ((level || "").toUpperCase()) {
    case "LOW":
      return "border-emerald-400/35 bg-emerald-500/15 text-emerald-200";
    case "MEDIUM":
      return "border-amber-400/35 bg-amber-500/15 text-amber-100";
    case "HIGH":
      return "border-orange-400/35 bg-orange-500/15 text-orange-200";
    case "CRITICAL":
      return "border-rose-400/45 bg-rose-500/20 text-rose-200";
    default:
      return "border-slate-500/35 bg-slate-500/10 text-slate-300";
  }
}

export function decisionClasses(decision: string | null | undefined): string {
  switch ((decision || "").toUpperCase()) {
    case "ALLOW":
      return "border-emerald-400/35 bg-emerald-500/15 text-emerald-200";
    case "HUMAN_REVIEW":
      return "border-amber-400/35 bg-amber-500/15 text-amber-100";
    case "BLOCK":
      return "border-rose-400/40 bg-rose-500/20 text-rose-200";
    default:
      return "border-slate-500/35 bg-slate-500/10 text-slate-300";
  }
}

export function identityStatusClasses(status: string | null | undefined): string {
  switch ((status || "").toLowerCase()) {
    case "confirmed":
      return "border-emerald-400/35 bg-emerald-500/15 text-emerald-200";
    case "merged":
      return "border-violet-400/35 bg-violet-500/15 text-violet-200";
    case "probable":
      return "border-amber-400/35 bg-amber-500/15 text-amber-100";
    case "possible":
      return "border-sky-400/35 bg-sky-500/15 text-sky-200";
    case "rejected":
      return "border-rose-400/35 bg-rose-500/15 text-rose-200";
    default:
      return "border-slate-500/35 bg-slate-500/10 text-slate-300";
  }
}
