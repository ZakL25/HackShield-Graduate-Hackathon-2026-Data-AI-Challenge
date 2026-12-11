"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type Model, postApi } from "@/lib/api";
import { useApi } from "@/lib/queries";
import { ClaimTable, Empty, Pending, RequestError } from "@/components/data/shared";

export function ClaimsCatalogue({ review = false }: { review?: boolean }) {
  const router = useRouter();
  const client = useQueryClient();
  const [search, setSearch] = useState("");
  const [route, setRoute] = useState("");
  const [offset, setOffset] = useState(0);
  const [caseId, setCaseId] = useState("");
  const [uploadMode, setUploadMode] = useState(false);
  const [declaration, setDeclaration] = useState<File | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const params = new URLSearchParams({ offset: String(offset), limit: "20" });
  if (search && !review) params.set("search", search);
  if (route) params.set("route", route);
  const query = useApi<Model<"ClaimPage"> | Model<"ReviewQueue">>((review ? "/api/review/queue?" : "/api/claims?") + params.toString());
  const cases = useApi<Model<"OfficialCase">[]>(review ? null : "/api/claims/official-cases");
  const create = useMutation({
    mutationFn: () => {
      const data = new FormData();
      if (uploadMode) { if (declaration) data.append("declaration", declaration); files.forEach(file => data.append("files", file)); }
      else data.append("case_id", caseId);
      return postApi<Model<"ClaimDetail">>("/api/claims", data);
    },
    onSuccess: async claim => { await client.invalidateQueries({ queryKey: ["api"] }); router.push("/claims/" + encodeURIComponent(claim.claim_id)); },
  });
  return <div className="catalogue">
    {!review && <section className="import-desk"><div className="section-title"><h2>Ouvrir un dossier</h2><span>01 / IMPORT</span></div>
      <div className="form-toolbar"><button className={!uploadMode ? "text-button selected" : "text-button"} aria-pressed={!uploadMode} onClick={() => setUploadMode(false)}>Cas synthétique officiel</button><button className={uploadMode ? "text-button selected" : "text-button"} aria-pressed={uploadMode} onClick={() => setUploadMode(true)}>Pièces locales</button></div>
      <form onSubmit={event => { event.preventDefault(); create.mutate(); }}>
        {uploadMode ? <div className="form-grid"><label>Déclaration JSON<input type="file" required accept=".json,application/json" onChange={event => setDeclaration(event.target.files?.[0] ?? null)}/></label><label>Pièces : devis, photos, audio<input type="file" multiple accept=".txt,.pdf,.png,.jpg,.jpeg,.wav,.mp3,.flac,.ogg,.webm,.m4a" onChange={event => setFiles(Array.from(event.target.files ?? []))}/></label><p className="subtle">L’audio est facultatif. Les SVG utilisateur ne sont pas autorisés. Les limites sont contrôlées par le serveur.</p></div> : <><RequestError error={cases.error} retry={() => void cases.refetch()}/><label>Entrée du catalogue<select required aria-label="Cas officiel" value={caseId} onChange={event => setCaseId(event.target.value)}><option value="">Choisir un cas</option>{cases.data?.map(item => <option key={item.case_id} value={item.case_id}>{item.case_id} · {item.incident_type} · {item.document_count} pièces</option>)}</select></label><p className="subtle">Il s’agit d’entrées de test synthétiques, pas de prédictions préchargées. L’analyse sera lancée depuis le dossier.</p></>}
        <button type="submit" className="button" disabled={create.isPending || (uploadMode ? !declaration : !caseId)}>{create.isPending ? "Import en cours…" : "Créer le dossier"}</button><RequestError error={create.error}/>
      </form>
    </section>}
    <div className="section-title"><h2>{review ? "Dossiers à examiner" : "Registre des sinistres"}</h2><button className="text-button" onClick={() => void query.refetch()}>Actualiser</button></div>
    <div className="form-toolbar">{!review && <label>Recherche<input value={search} onChange={event => { setSearch(event.target.value); setOffset(0); }} placeholder="Référence du dossier"/></label>}<label>Routage<select value={route} onChange={event => { setRoute(event.target.value); setOffset(0); }}><option value="">Tous les routages</option>{!review && <option value="automatic">Automatique</option>}<option value="human_review">Revue humaine</option><option value="fraud_review">Revue fraude</option></select></label></div>
    {query.isPending && <Pending/>}<RequestError error={query.error} retry={() => void query.refetch()}/>
    {query.data && (query.data.items.length ? <ClaimTable items={query.data.items}/> : <Empty>Aucun dossier ne correspond à cette sélection.</Empty>)}
    {query.data && <div className="pagination"><span>{query.data.total} dossier(s)</span><button className="text-button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>Précédent</button><button className="text-button" disabled={offset + 20 >= query.data.total} onClick={() => setOffset(offset + 20)}>Suivant</button></div>}
  </div>;
}
