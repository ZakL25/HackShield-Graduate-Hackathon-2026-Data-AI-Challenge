"use client";
import { useRef, useState } from "react";
import { Panel, StatusBadge, UnavailableState } from "@/components/ui/primitives";
const tabs = [
  ["live", "Analyse en direct"],
  ["decision", "Décision"],
  ["evidence", "Preuves & médias"],
  ["contract", "Contrats"],
  ["graph", "Carte des preuves"],
  ["requests", "Pièces demandées"],
  ["replay", "Replay"],
  ["whatif", "Et si ?"],
  ["letter", "Projet de courrier"],
] as const;
const descriptions: Record<string, string> = {
  live: "Les événements et durées seront affichés uniquement après réception d’un run réel.",
  decision: "Couverture, routage et risque seront affichés séparément, avec leurs preuves et clauses.",
  evidence: "Photos annotées, documents et OCR, audio et transcription seront reliés aux preuves de la version consultée.",
  contract: "La pertinence documentaire sera distinguée des conditions contractuelles satisfaites, non satisfaites ou inconnues.",
  graph: "Les liens proviendront exclusivement des relations retournées par le backend.",
  requests: "Chaque demande précisera la pièce, sa justification et les formats autorisés, sans promettre d’acceptation.",
  replay: "Versions, différences et interventions humaines attendent les snapshots et la vérification serveur.",
  whatif: "Les modifications hypothétiques seront isolées du dossier officiel et de son historique.",
  letter: "Le projet de courrier sera produit par le backend, avec ses références et ses prochaines étapes.",
};
const agents = ["Input Validator", "Form Agent", "PDF Extraction", "OCR Agent", "YOLO-World Detector", "SAM Segmenter", "Vision Language Model", "Vision Fusion", "Whisper Audio Agent", "Hybrid Contract RAG", "EvidenceStore Validator", "Consistency Engine", "Fraud Engine", "Blind Arbitrator", "Evidence Auditor", "Decision Letter Generator"];
export function ClaimWorkspace() {
  const [selected, setSelected] = useState(0);
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const active = tabs[selected][0];
  function move(index: number) { const target = (index + tabs.length) % tabs.length; setSelected(target); refs.current[target]?.focus(); }
  return <div className="case-layout">
    <Panel className="tabs" role="tablist" aria-label="Sections du dossier" aria-orientation="vertical">{tabs.map(([id, label], index) => <button key={id} ref={el => { refs.current[index] = el; }} id={"tab-" + id} role="tab" aria-label={label} aria-selected={index === selected} aria-controls={"panel-" + id} tabIndex={index === selected ? 0 : -1} className="tab" data-index={String(index + 1).padStart(2, "0")} onClick={() => setSelected(index)} onKeyDown={event => { if ((event.key === "ArrowRight" || event.key === "ArrowDown")) { event.preventDefault(); move(selected + 1); } if ((event.key === "ArrowLeft" || event.key === "ArrowUp")) { event.preventDefault(); move(selected - 1); } if (event.key === "Home") { event.preventDefault(); move(0); } if (event.key === "End") { event.preventDefault(); move(tabs.length - 1); } }}>{label}</button>)}</Panel>
    <Panel id={"panel-" + active} role="tabpanel" aria-labelledby={"tab-" + active} tabIndex={0}>
      {active === "whatif" && <StatusBadge tone="simulation">Simulation — aucune modification officielle</StatusBadge>}
      {active === "letter" && <div className="notice">Projet de courrier à valider par un gestionnaire.</div>}
      <UnavailableState title={tabs[selected][1] + " : en attente d’intégration"}>{descriptions[active]}</UnavailableState>
      {active === "live" && <><p className="subtle">Modules prévus — aucun état d’exécution reçu</p><div className="module-grid">{agents.map(agent => <div key={agent} className="module-row"><span>{agent}</span><StatusBadge>Non connecté</StatusBadge></div>)}</div></>}
    </Panel>
  </div>;
}

