"use client";
import Link from "next/link";
import { ApiError, dateLabel, type Model } from "@/lib/api";
import { StatusBadge } from "@/components/ui/primitives";

export const routeLabels = { automatic: "Automatique", human_review: "Revue humaine", fraud_review: "Revue fraude" };
export const coverageLabels = { covered: "Couvert", not_covered: "Non couvert", undetermined: "À déterminer" };
export function RequestError({ error, retry }: { error: Error | null; retry?: () => void }) {
  if (!error) return null;
  return <div className="request-error" role="alert"><strong>{error.message}</strong>{error instanceof ApiError && <small>{error.status || "Réseau"} / {error.code}</small>}{error instanceof ApiError && error.status === 409 && <p>Le dossier a changé ou une opération est en cours. Actualisez avant de réessayer.</p>}{retry && <button className="text-button" onClick={retry}>Réessayer</button>}</div>;
}
export function Coverage({ value }: { value: Model<"ClaimSummary">["coverage_decision"] }) {
  return value == null ? <StatusBadge>Non analysé</StatusBadge> : <StatusBadge tone={value === "covered" ? "covered" : value === "not_covered" ? "declined" : "review"}>{coverageLabels[value]}</StatusBadge>;
}
export function ClaimTable({ items }: { items: Model<"ClaimSummary">[] }) {
  return <div className="table-scroll"><table className="data-table"><thead><tr><th>Dossier / entrée</th><th>Couverture</th><th>Routage</th><th>Indice de risque</th><th>Version</th><th>Mis à jour</th></tr></thead><tbody>
    {items.map(item => <tr key={item.claim_id}><td><Link className="text-link" href={"/claims/" + encodeURIComponent(item.claim_id)}>{item.claim_id}</Link><small>{item.case_id ? "Entrée synthétique · " + item.case_id : "Import local"}</small></td><td><Coverage value={item.coverage_decision}/></td><td>{item.route ? routeLabels[item.route] : "En attente"}</td><td>{item.fraud_risk === "unknown" || item.fraud_risk == null ? "Inconnu" : (item.fraud_risk === "high" ? "Élevé" : "Faible") + " · " + Math.round((item.observed_risk ?? 0) * 100) + " points"}</td><td>{item.version ?? "—"}</td><td>{dateLabel(item.updated_at)}</td></tr>)}
  </tbody></table></div>;
}
export function Pending({ children = "Chargement des données…" }: { children?: React.ReactNode }) { return <p role="status" className="data-pending">{children}</p>; }
export function Empty({ children }: { children: React.ReactNode }) { return <p className="data-empty">{children}</p>; }
