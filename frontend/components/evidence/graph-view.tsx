"use client";
import { ReactFlow, Background, Controls, type Node, type Edge } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { Model } from "@/lib/api";
export function GraphView({ graph, onEvidence }: { graph: Model<"EvidenceGraph">; onEvidence: (id: string) => void }) {
  const columns = { claim: 0, evidence: 1, finding: 2, clause: 3 };
  const rows = { claim: 0, evidence: 0, finding: 0, clause: 0 };
  const nodes: Node[] = graph.nodes.map(node => ({ id: node.id, position: { x: columns[node.kind] * 290, y: rows[node.kind]++ * 115 }, data: { label: node.label, evidenceId: node.evidence_id }, style: { width: 245, background: "var(--surface)", color: "var(--foreground)", borderColor: "var(--border)", fontFamily: "Source Sans 3", borderRadius: 2, fontSize: 12 } }));
  const colors = { contains: "#64748b", supports: "#047857", contradicts: "#dc2626", clause: "#7c3aed", uncertain: "#b45309" };
  const edges: Edge[] = graph.edges.map(edge => ({ id: edge.id, source: edge.source, target: edge.target, label: edge.relation, style: { stroke: colors[edge.relation], strokeDasharray: edge.relation === "uncertain" ? "5 5" : undefined }, labelStyle: { fontSize: 11 } }));
  return <><p className="subtle">Vert : soutien · rouge : contradiction · violet : clause · pointillé : incertitude. Les liens viennent du backend.</p><div className="evidence-graph"><ReactFlow nodes={nodes} edges={edges} fitView nodesDraggable={false} onNodeClick={(_, node) => { if (typeof node.data.evidenceId === "string") onEvidence(node.data.evidenceId); }}><Background/><Controls/></ReactFlow></div></>;
}
