"use client";
import { useCallback, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { claimPath, downloadExport, postApi, type Model, versionPath } from "@/lib/api";
import { useApi } from "@/lib/queries";
import { Pending, RequestError, Empty, Coverage } from "@/components/data/shared";
import { Panel } from "@/components/ui/primitives";
import { SourceViewer } from "@/components/evidence/source-viewer";
import { GraphView } from "@/components/evidence/graph-view";
import { LiveRun } from "./live-run";
import { DecisionView } from "./decision-view";
import { ContractResults, CorrectionView, EvidenceBrowser, LetterView, ReplayView, RequestsView, WhatIfView } from "./investigation";
import { ExtensionsView } from "./extensions-view";

const tabs = [
  ["live", "Analyse en direct"], ["decision", "Décision"], ["evidence", "Preuves & médias"],
  ["contract", "Contrats"], ["graph", "Carte des preuves"], ["requests", "Pièces demandées"],
  ["replay", "Replay"], ["whatif", "Et si ?"], ["letter", "Projet de courrier"],
] as const;

function Snapshot({ claimId, version, active, onEvidence, onUpload, uploadBusy, uploadError, onVersion, onPublished }: {
  claimId: string; version: number; active: string; onEvidence: (id: string) => void;
  onUpload: (file: File) => void; uploadBusy: boolean; uploadError: Error | null; onVersion: (version: number) => void; onPublished: (version: number) => void;
}) {
  const decision = useApi<Model<"Decision">>(versionPath(claimId, "decision", version));
  const store = useApi<Model<"EvidenceStore">>(versionPath(claimId, "evidence", version));
  const extensions = useApi<Model<"ExtensionReport">>(versionPath(claimId, "extensions", version));
  const graph = useApi<Model<"EvidenceGraph">>(active === "graph" ? versionPath(claimId, "graph", version) : null);
  return <>
    {active === "decision" && <><RequestError error={decision.error} retry={() => void decision.refetch()}/>{decision.isPending && <Pending/>}{decision.data && <DecisionView decision={decision.data} onEvidence={onEvidence}/>}</>}
    {(active === "evidence" || active === "contract") && <><RequestError error={store.error}/>{store.isPending && <Pending/>}{store.data && <EvidenceBrowser store={store.data} onEvidence={onEvidence} contracts={active === "contract"}/>}<RequestError error={extensions.error}/>{extensions.data && (active === "contract" ? <ContractResults extensions={extensions.data}/> : <ExtensionsView extensions={extensions.data} onEvidence={onEvidence}/>)}</>}
    {active === "graph" && <><RequestError error={graph.error}/>{graph.isPending && <Pending/>}{graph.data && <GraphView graph={graph.data} onEvidence={onEvidence}/>}</>}
    {active === "requests" && <><RequestError error={decision.error}/>{decision.data && <RequestsView decision={decision.data} onUpload={onUpload} busy={uploadBusy} error={uploadError}/>}</>}
    {active === "replay" && <ReplayView key={version} claimId={claimId} currentVersion={version} onVersion={onVersion}/>}
    {active === "whatif" && <><RequestError error={store.error}/>{store.data && <WhatIfView key={version} claimId={claimId} version={version} store={store.data}/>}</>}
    {active === "letter" && <LetterView claimId={claimId} version={version} onEvidence={onEvidence}/>}
    {active === "decision" && store.data && <CorrectionView key={version} claimId={claimId} version={version} store={store.data} onPublished={onPublished}/>}
  </>;
}

export function ClaimWorkspace({ claimId }: { claimId: string }) {
  const client = useQueryClient();
  const detail = useApi<Model<"ClaimDetail">>(claimPath(claimId));
  const health = useApi<Model<"Health">>("/api/health");
  const history = useApi<Model<"VersionHistory">>(detail.data?.version ? claimPath(claimId) + "/versions" : null);
  const [selected, setSelected] = useState(0);
  const [runId, setRunId] = useState<string | null>(null);
  const [version, setVersion] = useState<number | null>(null);
  const [source, setSource] = useState<string | null>(null);
  const [bypass, setBypass] = useState(false);
  const [exportError, setExportError] = useState<Error | null>(null);
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const active = tabs[selected][0];
  const displayedVersion = version ?? detail.data?.version ?? null;
  const currentRunId = runId ?? detail.data?.active_run_id ?? null;
  const published = useCallback((number: number) => { setVersion(number); setSource(null); void client.invalidateQueries({ queryKey: ["api"] }); }, [client]);
  const process = useMutation({ mutationFn: () => postApi<Model<"RunAccepted">>(claimPath(claimId) + "/process", { bypass_cache: bypass }), onSuccess: run => { setRunId(run.run_id); setSelected(0); void client.invalidateQueries({ queryKey: ["api", claimPath(claimId)] }); } });
  const upload = useMutation({ mutationFn: (file: File) => { const form = new FormData(); form.append("file", file); return postApi<Model<"DocumentAdded">>(claimPath(claimId) + "/documents", form); }, onSuccess: result => { setRunId(result.run.run_id); setSelected(0); void client.invalidateQueries({ queryKey: ["api", claimPath(claimId)] }); } });
  function move(index: number) { const target = (index + tabs.length) % tabs.length; setSelected(target); refs.current[target]?.focus(); }
  const busy = process.isPending || upload.isPending || !!detail.data?.active_run_id;
  const chooseVersion = (number: number) => { setVersion(number); setSource(null); setSelected(1); };

  return <div className="claim-workspace">
    <RequestError error={detail.error} retry={() => void detail.refetch()}/>{detail.isPending && <Pending>Ouverture du dossier…</Pending>}
    {detail.data && <>
      <div className="claim-context"><div><span className="subtle">Dernière décision publiée · version {detail.data.version ?? "—"}</span><Coverage value={detail.data.coverage_decision}/><span className="subtle">{detail.data.case_id ? "Entrée synthétique · " + detail.data.case_id : "Import local"} · {detail.data.documents.length} pièces</span></div><div className="form-toolbar">
        <label>Version consultée<select aria-label="Version consultée" value={displayedVersion ?? ""} disabled={!displayedVersion} onChange={event => chooseVersion(Number(event.target.value))}>{!displayedVersion && <option value="">Aucune version publiée</option>}{history.data?.items.map(item => <option key={item.version} value={item.version}>{item.version}{item.version === detail.data.version ? " · dernière publiée" : " · historique"}</option>)}</select></label>
        <button className="button" disabled={busy} onClick={() => process.mutate()}>{busy ? "Analyse en cours…" : detail.data.version ? "Relancer l’analyse" : "Lancer l’analyse"}</button><button className="text-button" onClick={async () => { try { await downloadExport(claimId); setExportError(null); } catch (error) { setExportError(error as Error); } }}>Exporter JSON</button>
      </div></div>
      <label className="checkbox-label"><input type="checkbox" checked={bypass} onChange={event => setBypass(event.target.checked)}/> Ignorer le cache pour la prochaine analyse (si un VLM est configuré).</label>
      <RequestError error={process.error}/><RequestError error={exportError}/>
      <details className="capabilities"><summary>Capacités et pièces du dossier</summary>{health.data && <div className="capability-statuses">{Object.entries(health.data.capabilities).map(([name, status]) => <span key={name}>{name} : <strong>{status === "disabled" ? "désactivé" : "configuré, exécution à vérifier"}</strong></span>)}</div>}<RequestError error={health.error}/><ul>{detail.data.documents.map(document => <li key={document.document_id}>{document.name} · {document.mime_type} · {document.origin}</li>)}</ul></details>
      {currentRunId && displayedVersion && <div className="notice">Version consultée : {displayedVersion}. Une analyse en cours ou échouée ne remplace pas une décision déjà publiée.</div>}
      <div className="case-layout"><Panel className="tabs" role="tablist" aria-label="Sections du dossier" aria-orientation="vertical">{tabs.map(([id, label], index) => <button key={id} ref={el => { refs.current[index] = el; }} id={"tab-" + id} role="tab" aria-label={label} aria-selected={index === selected} aria-controls={"panel-" + id} tabIndex={index === selected ? 0 : -1} className="tab" data-index={String(index + 1).padStart(2, "0")} onClick={() => setSelected(index)} onKeyDown={event => { if (["ArrowRight", "ArrowDown"].includes(event.key)) { event.preventDefault(); move(selected + 1); } if (["ArrowLeft", "ArrowUp"].includes(event.key)) { event.preventDefault(); move(selected - 1); } if (event.key === "Home") { event.preventDefault(); move(0); } if (event.key === "End") { event.preventDefault(); move(tabs.length - 1); } }}>{label}</button>)}</Panel>
        <Panel id={"panel-" + active} role="tabpanel" aria-labelledby={"tab-" + active} tabIndex={0}>
          <div hidden={active !== "live"}>{currentRunId ? <LiveRun key={currentRunId} claimId={claimId} runId={currentRunId} onPublished={published} onEvidence={setSource}/> : <Empty>Lancez une analyse pour suivre ses étapes réelles. Aucun événement n’est simulé.</Empty>}</div>
          {active !== "live" && (displayedVersion ? <Snapshot claimId={claimId} version={displayedVersion} active={active} onEvidence={setSource} onUpload={file => upload.mutate(file)} uploadBusy={busy} uploadError={upload.error} onVersion={chooseVersion} onPublished={published}/> : <Empty>Aucune décision publiée. Lancez d’abord l’analyse.</Empty>)}
        </Panel>
      </div>
      {displayedVersion && source && <SourceViewer key={source + displayedVersion} claimId={claimId} evidenceId={source} version={displayedVersion} onClose={() => setSource(null)}/>}
    </>}
  </div>;
}
