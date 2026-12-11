"use client";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { claimPath, postApi, type Model, euro, versionPath, dateLabel, saveFile } from "@/lib/api";
import { useApi } from "@/lib/queries";
import { Empty, Pending, RequestError, coverageLabels, routeLabels } from "@/components/data/shared";
import { DecisionView, EvidenceRefs } from "./decision-view";
import { StatusBadge } from "@/components/ui/primitives";

export function EvidenceBrowser({ store, onEvidence, contracts = false }: { store: Model<"EvidenceStore">; onEvidence: (id: string) => void; contracts?: boolean }) {
  const [family, setFamily] = useState("");
  const items = store.evidences.filter(evidence => contracts ? evidence.source_type === "contract" : (!family || evidence.source_type === family));
  return <><div className="section-title"><h2>{contracts ? "Clauses et police originales" : "Le registre des preuves"}</h2><span>{items.length} preuve(s)</span></div>
    {!contracts && <label className="inline-label">Type de pièce<select value={family} onChange={event => setFamily(event.target.value)}><option value="">Toutes les sources</option>{["form", "pdf", "image", "audio", "contract"].map(type => <option key={type}>{type}</option>)}</select></label>}
    <p className="subtle">La confiance d’extraction n’est pas une probabilité de vérité du récit.</p>
    {items.length ? items.map(evidence => <article className="evidence-row" key={evidence.evidence_id}><div><StatusBadge>{evidence.source_type}</StatusBadge><p>{evidence.claim}</p><span className="subtle">{evidence.source_ref} · confiance {evidence.confidence.toFixed(2)}</span><details><summary>Provenance et champs extraits</summary><pre className="document-text">{JSON.stringify(evidence.attributes ?? {}, null, 2)}</pre></details></div><button className="text-button" onClick={() => onEvidence(evidence.evidence_id)}>Voir la source</button></article>) : <Empty>Aucune preuve disponible pour ce type.</Empty>}
  </>;
}

export function RequestsView({ decision, onUpload, busy, error }: { decision: Model<"Decision">; onUpload: (file: File) => void; busy: boolean; error: Error | null }) {
  const [file, setFile] = useState<File | null>(null);
  return <><div className="section-title"><h2>Pièces complémentaires</h2><span>VERSION {decision.version}</span></div>{decision.evidence_requests.length ? decision.evidence_requests.map(request => <article className="finding" key={request.blocker_code}><span className="eyebrow">{request.blocker_code}</span><h3>{request.request_text}</h3><p>{request.verifies}</p><small>Clauses : {request.clause_ids.join(", ")} · formats : {request.accepted_formats.join(", ")}</small></article>) : <Empty>Aucune demande de pièce pour cette version.</Empty>}
    <form onSubmit={event => { event.preventDefault(); if (file) onUpload(file); }} className="case-section"><label>Ajouter une pièce et relancer l’analyse<input type="file" required accept=".txt,.pdf,.png,.jpg,.jpeg,.wav,.mp3,.flac,.ogg,.webm,.m4a" onChange={event => setFile(event.target.files?.[0] ?? null)}/></label><p className="subtle">Le serveur conserve la pièce originale et ne publie une nouvelle décision qu’après validation. L’ajout ne garantit pas l’acceptation.</p><button className="button" disabled={busy || !file}>{busy ? "Envoi…" : "Ajouter et analyser"}</button><RequestError error={error}/></form>
  </>;
}
export function ReplayView({ claimId, currentVersion, onVersion }: { claimId: string; currentVersion: number; onVersion: (version: number) => void }) {
  const history = useApi<Model<"VersionHistory">>(claimPath(claimId) + "/versions");
  const [from, setFrom] = useState(1);
  const [to, setTo] = useState(currentVersion);
  const diff = useApi<Model<"VersionDiff">>(from !== to ? claimPath(claimId) + "/versions/diff?from=" + from + "&to=" + to : null);
  return <><div className="section-title"><h2>Decision Replay</h2>{history.data && <StatusBadge tone={history.data.chain_valid ? "covered" : "declined"}>Chaîne {history.data.chain_valid ? "vérifiée" : "invalide"}</StatusBadge>}</div>
    <p className="subtle">Vérification serveur des empreintes. Une réécriture complète de la chaîne nécessite une tête de confiance externe pour être détectée.</p>
    {history.isPending && <Pending/>}<RequestError error={history.error}/>
    {history.data && <><ol className="version-list">{history.data.items.map(item => <li key={item.version}><button className="text-button" onClick={() => onVersion(item.version)}>Consulter la version {item.version}</button><span>{dateLabel(item.timestamp)}</span><strong>{routeLabels[item.decision.route]}</strong><small>{item.trigger}</small>{item.intervention && <details><summary>Intervention humaine · {item.intervention.actor_id}</summary>{item.intervention.corrections.map((correction, index) => <p key={index}>{correction.reason} · justificatif : {correction.supporting_ref}</p>)}</details>}</li>)}</ol><div className="form-toolbar"><label>De<select aria-label="Version de départ" value={from} onChange={event => setFrom(Number(event.target.value))}>{history.data.items.map(item => <option key={item.version} value={item.version}>{item.version}</option>)}</select></label><label>À<select aria-label="Version d’arrivée" value={to} onChange={event => setTo(Number(event.target.value))}>{history.data.items.map(item => <option key={item.version} value={item.version}>{item.version}</option>)}</select></label></div></>}
    {from === to ? <Empty>Choisissez deux versions différentes pour comparer.</Empty> : diff.isPending ? <Pending/> : null}<RequestError error={diff.error}/>
    {diff.data && <div className="replay-diff" data-testid="version-diff"><p>{coverageLabels[diff.data.before.coverage_decision]} → {coverageLabels[diff.data.after.coverage_decision]}</p><p>{routeLabels[diff.data.before.route]} → {routeLabels[diff.data.after.route]}</p><p>{euro(diff.data.before.eligible_amount_eur)} → {euro(diff.data.after.eligible_amount_eur)}</p><p>Risque observé : {Math.round(diff.data.before.observed_risk * 100)} → {Math.round(diff.data.after.observed_risk * 100)} points</p><p>Preuves ajoutées : {diff.data.evidence_added.length} · retirées : {diff.data.evidence_removed.length} · révisées : {diff.data.evidence_revised.length}</p><p>Règles levées : {diff.data.rules_resolved.join(", ") || "Aucune"}</p><p>Règles nouvelles : {diff.data.rules_added.join(", ") || "Aucune"}</p></div>}
  </>;
}

export function WhatIfView({ claimId, version, store }: { claimId: string; version: number; store: Model<"EvidenceStore"> }) {
  const [evidenceId, setEvidenceId] = useState("");
  const [operation, setOperation] = useState<"replace" | "disable">("replace");
  const [field, setField] = useState<"date" | "amount_eur" | "zone">("amount_eur");
  const [value, setValue] = useState("");
  const [simulatedEvidence, setSimulatedEvidence] = useState<string | null>(null);
  const simulation = useMutation({ mutationFn: () => {
    const item: Model<"WhatIfRequest">["operations"][number] = operation === "disable" ? { operation, evidence_id: evidenceId } : { operation, evidence_id: evidenceId, field, value: field === "amount_eur" ? Number(value) : value };
    return postApi<Model<"WhatIfResult">>(claimPath(claimId) + "/whatif", { base_version: version, operations: [item] } satisfies Model<"WhatIfRequest">);
  } });
  return <><StatusBadge tone="simulation">Simulation — aucune modification officielle</StatusBadge><h2 className="spaced-title">Et si cette preuve changeait ?</h2><p className="subtle">La simulation utilise la version {version}. Elle n’appelle pas de modèle et ne crée aucune version officielle.</p>
    <form onSubmit={event => { event.preventDefault(); setSimulatedEvidence(null); simulation.mutate(); }}><div className="form-grid"><label>Preuve<select required value={evidenceId} onChange={event => setEvidenceId(event.target.value)}><option value="">Choisir une preuve</option>{store.evidences.filter(item => item.source_type !== "contract").map(item => <option key={item.evidence_id} value={item.evidence_id}>{item.claim.slice(0, 110)}</option>)}</select></label><label>Opération<select value={operation} onChange={event => setOperation(event.target.value as typeof operation)}><option value="replace">Modifier une valeur</option><option value="disable">Retirer la preuve</option></select></label>{operation === "replace" && <><label>Champ<select value={field} onChange={event => setField(event.target.value as typeof field)}><option value="amount_eur">Montant EUR</option><option value="date">Date</option><option value="zone">Zone</option></select></label><label>Valeur hypothétique<input required type={field === "amount_eur" ? "number" : field === "date" ? "date" : "text"} min={field === "amount_eur" ? "0" : undefined} step={field === "amount_eur" ? ".01" : undefined} value={value} onChange={event => setValue(event.target.value)}/></label></>}</div><button className="button" disabled={simulation.isPending || !evidenceId}>{simulation.isPending ? "Recalcul…" : "Calculer la simulation"}</button></form><RequestError error={simulation.error}/>
    {simulation.data && <div className="simulation-result"><h3>Décision réelle : {coverageLabels[simulation.data.before.coverage_decision]} / {routeLabels[simulation.data.before.route]}</h3><h3>Résultat hypothétique</h3><DecisionView decision={simulation.data.after} onEvidence={setSimulatedEvidence}/>{simulatedEvidence && <div className="notice">Preuve dans le snapshot simulé : {simulation.data.evidence.evidences.find(item => item.evidence_id === simulatedEvidence)?.claim ?? "Référence absente"}</div>}</div>}
  </>;
}
export function CorrectionView({ claimId, version, store, onPublished }: { claimId: string; version: number; store: Model<"EvidenceStore">; onPublished: (version: number) => void }) {
  const [id, setId] = useState("");
  const [field, setField] = useState<"date" | "amount_eur" | "zone">("date");
  const [value, setValue] = useState("");
  const [reason, setReason] = useState("");
  const [statement, setStatement] = useState("");
  const [support, setSupport] = useState("");
  const correction = useMutation({ mutationFn: () => postApi<Model<"DecisionVersion">>(claimPath(claimId) + "/review/corrections", { expected_version: version, corrections: [{ evidence_id: id, field, value, reason, statement, supporting_ref: support }] } satisfies Model<"ReviewRequest">), onSuccess: result => onPublished(result.version) });
  return <details className="review-editor"><summary>Correction humaine documentée</summary><p className="notice">Les originaux sont conservés. Une correction publiée crée une version et une intervention dans l’audit.</p><form onSubmit={event => { event.preventDefault(); correction.mutate(); }}><div className="form-grid"><label>Preuve<select required value={id} onChange={event => setId(event.target.value)}><option value="">Choisir</option>{store.evidences.filter(item => item.source_type !== "contract").map(item => <option key={item.evidence_id} value={item.evidence_id}>{item.claim.slice(0, 100)}</option>)}</select></label><label>Champ<select value={field} onChange={event => setField(event.target.value as typeof field)}><option value="date">Date</option><option value="amount_eur">Montant</option><option value="zone">Zone</option></select></label><label>Valeur corrigée<input required value={value} onChange={event => setValue(event.target.value)}/></label><label>Observation corrigée<input required maxLength={2000} value={statement} onChange={event => setStatement(event.target.value)}/></label><label>Justification<input required maxLength={2000} value={reason} onChange={event => setReason(event.target.value)}/></label><label>Référence du justificatif<input required maxLength={300} value={support} onChange={event => setSupport(event.target.value)}/></label></div><button className="button" disabled={correction.isPending}>{correction.isPending ? "Publication…" : "Publier une nouvelle version"}</button><RequestError error={correction.error}/></form></details>;
}
export function LetterView({ claimId, version, onEvidence }: { claimId: string; version: number; onEvidence: (id: string) => void }) {
  const query = useApi<Model<"DraftLetter">>(versionPath(claimId, "letter", version));
  const [copyState, setCopyState] = useState("");
  return <><StatusBadge tone="review">Projet de courrier à valider par un gestionnaire</StatusBadge>{query.isPending && <Pending/>}<RequestError error={query.error}/>
    {query.data && <><div className="form-toolbar no-print"><button className="text-button" onClick={async () => { try { await navigator.clipboard.writeText(query.data!.text); setCopyState("Texte copié."); } catch { setCopyState("Copie indisponible. Utilisez le téléchargement."); } }}>Copier le texte</button><button className="text-button" onClick={() => saveFile(query.data!.text, "text/plain;charset=utf-8", claimId + "-projet-courrier.txt")}>Télécharger</button><button className="text-button" onClick={() => window.print()}>Imprimer / PDF</button><span role="status">{copyState}</span></div><article className="decision-letter"><h2>{query.data.subject}</h2><p className="subtle">Version {query.data.decision_version} · statut {query.data.status}</p><pre>{query.data.text}</pre><div className="no-print"><EvidenceRefs ids={query.data.evidence_ids} onEvidence={onEvidence}/></div></article></>}
  </>;
}
export function ContractResults({ extensions }: { extensions: Model<"ExtensionReport"> }) {
  const rag = extensions.contract_retrieval;
  return <section className="case-section"><h3>Recherche documentaire</h3>{rag ? <><p>Méthode : {rag.mode}</p><p className="subtle">La pertinence d’une clause n’est pas son applicabilité et les scores ne sont pas des probabilités de couverture.</p>{rag.hits.map(hit => <p key={hit.clause_id}>{hit.rank}. {hit.clause_id} · {hit.score_type ?? "Méthode non fournie"} : {hit.score ?? "Non mesuré"}</p>)}{rag.limits.map(limit => <p className="notice" key={limit}>{limit}</p>)}</> : <Empty>Aucun résultat de recherche contractuelle disponible.</Empty>}</section>;
}
