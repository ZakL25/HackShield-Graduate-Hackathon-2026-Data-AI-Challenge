"use client";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type Model, postApi } from "@/lib/api";
import { useApi } from "@/lib/queries";
import { Empty, Pending, RequestError } from "./shared";
import { ConfusionMatrix, ResearchLab } from "./research-lab";

export function RedTeamLab() {
  const client = useQueryClient();
  const query = useApi<Model<"RedTeamResults">>("/api/redteam/results");
  const [status, setStatus] = useState("");
  const run = useMutation({ mutationFn: () => postApi<Model<"RedTeamResults">>("/api/redteam/run"), onSuccess: async result => { client.setQueryData(["api", "/api/redteam/results"], result); } });
  const items = query.data?.cases.filter(item => !status || item.status === status) ?? [];
  return <><div className="form-toolbar"><button className="button" disabled={run.isPending} onClick={() => run.mutate()}>{run.isPending ? "Tests en cours…" : "Lancer les contrôles synthétiques"}</button><label>Statut<select value={status} onChange={event => setStatus(event.target.value)}><option value="">Tous</option><option value="pass">Réussi</option><option value="fail">Échec</option><option value="skipped">Non exécuté</option></select></label></div><p className="subtle">Tests locaux sur données synthétiques. Les fournisseurs contrôlés sont distingués des inférences réelles.</p><RequestError error={run.error}/><RequestError error={query.error} retry={() => void query.refetch()}/>{query.isPending && <Pending/>}
    {query.data?.status === "not_run" && <Empty>Aucune campagne exécutée.</Empty>}
    {query.data?.status === "completed" && <div className="table-scroll"><table className="data-table"><thead><tr><th>Épreuve</th><th>Attendu</th><th>Observé</th><th>Statut / mode</th><th>Durée</th></tr></thead><tbody>{items.map(item => <tr key={item.id}><td>{item.label}</td><td>{item.expected}</td><td>{item.observed ?? "Non exécuté"}</td><td>{item.status} · {item.mode}</td><td>{item.elapsed_ms == null ? "Non mesurée" : item.elapsed_ms.toFixed(0) + " ms"}</td></tr>)}</tbody></table></div>}
  </>;
}
const metricLabels: Record<string, string> = { coverage_accuracy: "Exactitude couverture", route_accuracy: "Exactitude routage", minimum_clause_recall: "Rappel des clauses", human_review_rate: "Taux revue humaine", fraud_review_rate: "Taux revue fraude", suspect_precision: "Précision dossiers suspects", suspect_recall: "Rappel dossiers suspects", suspect_f1: "F1 dossiers suspects" };
export function EvaluationLab() {
  const query = useApi<Model<"EvaluationResults">>("/api/evaluation/results");
  const metrics = query.data?.metrics;
  return <><RequestError error={query.error} retry={() => void query.refetch()}/>{query.isPending && <Pending/>}
    {query.data?.status === "not_run" && <Empty>Aucun résultat d’évaluation généré. Les métriques restent non mesurées.</Empty>}
    {metrics && <><div className="section-title"><h2>Historique gelé : {metrics.evaluation_cases} dossiers synthétiques</h2><span>{metrics.schema_version}</span></div><p className="notice">Moteur 87e8ab0. Inférences exécutées sur un corpus synthétique réservé. Modalités non évaluées : {metrics.untested_modalities.join(", ") || "Aucune déclarée"}. Un benchmark synthétique ne démontre pas la performance sur de vrais sinistres.</p>
      {metrics.groups.map((group, index) => <section className="case-section" key={index}><h3>{String(group.mode)} · cache {String(group.cached)} · n = {String(group.n)}</h3><dl className="metric-list">{Object.entries(metricLabels).map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{typeof group[key] === "number" ? (group[key] * 100).toFixed(1) + " %" : "Non mesuré"}</dd></div>)}</dl><ConfusionMatrix title="Couverture" value={group.coverage_confusion_matrix}/><ConfusionMatrix title="Routage" value={group.route_confusion_matrix}/><details><summary>Latence, coût et matrices brutes</summary><pre className="document-text">{JSON.stringify({ couverture: group.coverage_confusion_matrix, routage: group.route_confusion_matrix, latence: group.latency, cout: group.cost_eur }, null, 2)}</pre></details></section>)}
      <details className="case-section"><summary>Résultats par modalité</summary><pre className="document-text">{JSON.stringify(metrics.modalities, null, 2)}</pre></details>
      <details className="case-section"><summary>Erreurs et faux positifs/négatifs</summary><pre className="document-text">{JSON.stringify({ indisponibles: metrics.unavailable_cases, decisions: metrics.decision_mismatches, extraction: metrics.extraction_errors, faux_positifs: metrics.false_positives, faux_negatifs: metrics.false_negatives }, null, 2)}</pre></details>
    </>}
    <ResearchLab/>
    {query.data && !query.data.metamorphic && <Empty>Aucun agrégat métamorphique publié. Les tests backend sont suivis séparément.</Empty>}
    {query.data?.metamorphic && <section className="case-section"><h3>Propriétés métamorphiques</h3><div className="table-scroll"><table className="data-table"><thead><tr><th>Propriété</th><th>Statut</th><th>Exemples</th><th>Violations</th></tr></thead><tbody>{query.data.metamorphic.properties.map(property => <tr key={property.property_id}><td>{property.property_id}</td><td>{property.status}</td><td>{property.examples}</td><td>{property.violations}</td></tr>)}</tbody></table></div></section>}
  </>;
}
