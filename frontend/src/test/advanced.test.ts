import { describe, expect, it } from "vitest";
import { decisionClasses, edgeGeometry, layoutGraph, riskClasses } from "../utils/advanced";
import type { IdentityEdge, IdentityNode } from "../types";

const nodes: IdentityNode[] = [
  { id: "lead-1", label: "Lead A", type: "lead" },
  { id: "email:1", label: "a@example.com", type: "email" },
  { id: "lead-2", label: "Lead B", type: "lead" },
];

describe("advanced graph helpers", () => {
  it("lays out all nodes deterministically with finite coordinates", () => {
    const first = layoutGraph(nodes, 600, 400);
    const second = layoutGraph(nodes, 600, 400);
    expect(first.nodes).toHaveLength(3);
    expect(first.nodes.map((n) => [n.id, n.x, n.y])).toEqual(second.nodes.map((n) => [n.id, n.x, n.y]));
    expect(first.nodes.every((n) => Number.isFinite(n.x) && Number.isFinite(n.y))).toBe(true);
  });

  it("computes trimmed edge geometry and skips missing endpoints", () => {
    const layout = layoutGraph(nodes, 600, 400);
    const positions = Object.fromEntries(layout.nodes.map((n) => [n.id, n]));
    const edge: IdentityEdge = { id: "e1", source: "lead-1", target: "email:1", relation: "HAS_EMAIL", confidence: 1, explanation: "test" };
    const geo = edgeGeometry(edge, positions);
    expect(geo).not.toBeNull();
    expect(Math.hypot(geo!.x2 - geo!.x1, geo!.y2 - geo!.y1)).toBeGreaterThan(0);
    expect(edgeGeometry({ ...edge, target: "missing" }, positions)).toBeNull();
  });

  it("maps policy risk and decision levels to distinct styles", () => {
    expect(riskClasses("CRITICAL")).toContain("rose");
    expect(riskClasses("LOW")).toContain("emerald");
    expect(riskClasses("medium")).toContain("amber");
    expect(decisionClasses("ALLOW")).toContain("emerald");
    expect(decisionClasses("BLOCK")).toContain("rose");
    expect(decisionClasses("HUMAN_REVIEW")).toContain("amber");
  });
});
