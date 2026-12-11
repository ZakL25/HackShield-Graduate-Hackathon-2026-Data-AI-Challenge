"use client";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApi } from "@/lib/queries";
import { Empty, Pending, RequestError } from "./shared";

type RecordValue = Record<string, unknown>;
type Manifest = { files: { name: string; bytes: number; sha256: string }[] };
const object = (value: unknown): RecordValue => value && typeof value === "object" && !Array.isArray(value) ? value as RecordValue : {};
const at = (value: unknown, ...keys: string[]): unknown => keys.reduce<unknown>((current, key) => object(current)[key], value);
const number = (value: unknown) => typeof value === "number" && Number.isFinite(value) ? value : null;
const display = (value: unknown) => value == null ? "Non mesuré" : typeof value === "number" ? value.toLocaleString("fr-FR", { maximumFractionDigits: 3 }) : String(value);
const percent = (value: unknown) => number(value) == null ? "Non mesuré" : (Number(value) * 100).toFixed(2) + " %";
type Row = { label: string; values: unknown[] };
function Table({ headers, rows }: { headers: string[]; rows: Row[] }) {
  return <div className="table-scroll"><table className="data-table"><thead><tr>{headers.map(header => <th key={header}>{header}</th>)}</tr></thead><tbody>{rows.map(row => <tr key={row.label}><th scope="row">{row.label}</th>{row.values.map((value, i) => <td key={i}>{display(value)}</td>)}</tr>)}</tbody></table></div>;
}
export function ConfusionMatrix({ value, title }: { value: unknown; title: string }) {
  const entries = Object.entries(object(value));
  const columns = Array.from(new Set(entries.flatMap(([, row]) => Object.keys(object(row)))));
  return <section><h4>{title}</h4><p className="subtle">Lignes : référence. Colonnes : prédiction. Une cellule absente vaut zéro dans cette matrice clairsemée.</p><Table headers={["Référence / prédiction", ...columns]} rows={entries.map(([key, row]) => ({ label: key, values: columns.map(column => object(row)[column] ?? 0) }))}/></section>;
}
function MeasuredBars({ data, label }: { data: { name: string; value: number }[]; label: string }) {
  if (!data.length) return null;
  return <figure aria-label={label}><figcaption>{label} · valeurs détaillées dans le tableau</figcaption><div style={{ width: "100%", height: 220, minWidth: 0 }}><ResponsiveContainer width="100%" height="100%"><BarChart data={data} margin={{ top: 15, right: 15, left: 0, bottom: 5 }}><CartesianGrid strokeDasharray="3 3" vertical={false}/><XAxis dataKey="name"/><YAxis domain={[0, 100]} unit=" %"/><Tooltip formatter={value => [String(value) + " %", label]}/><Bar dataKey="value" fill="#00008f" maxBarSize={65}/></BarChart></ResponsiveContainer></div></figure>;
}
function AudioResults({ data }: { data: RecordValue }) {
  const chart = Object.entries(object(data.models)).flatMap(([name, item]) => { const value = number(at(item, "extractors", "improved", "exact_expected_fact_accuracy")); return value == null ? [] : [{ name, value: value * 100 }]; });
  return <><MeasuredBars data={chart} label="Faits attendus correctement extraits"/><p>24 déclarations françaises synthétiques Piper · 56 faits attendus · CPU int8. Corpus distinct des 200 dossiers historiques.</p><Table headers={["Whisper", "WER", "Faits exacts avant", "Faits exacts après", "P95 / ms"]} rows={Object.entries(object(data.models)).map(([name, model]) => ({ label: name, values: [percent(at(model, "word_error_rate")), display(at(model, "extractors", "baseline", "correct_facts")) + " / " + display(at(model, "extractors", "baseline", "expected_facts")), display(at(model, "extractors", "improved", "correct_facts")) + " / " + display(at(model, "extractors", "improved", "expected_facts")), at(model, "latency", "p95_ms")] }))}/><p className="notice">Ces résultats caractérisent une voix de synthèse. Aucun taux sur des enregistrements humains réels n’est établi.</p></>;
}
function RagResults({ data }: { data: RecordValue }) {
  return <><p>{display(data.queries)} requêtes publiques FR/EN sur {display(data.clauses)} clauses synthétiques. La qualité du retrieval ne mesure pas une décision de couverture.</p><Table headers={["Méthode", "P@1", "R@3", "MRR", "Médiane / ms"]} rows={Object.entries(object(data.variants)).map(([name, item]) => ({ label: name, values: [percent(at(item, "subsets", "all", "precision_at_1")), percent(at(item, "subsets", "all", "recall_at_3")), display(at(item, "subsets", "all", "mrr")), at(item, "query_latency", "median_ms")] }))}/></>;
}
function VisionResults({ data }: { data: RecordValue }) {
  const metrics = object(data.metrics);
  return <><p>Partition déclarée : {display(data.split)} · photos : {display(data.photos)} · terminées : {display(data.completed)} · régions de référence : {display(data.reference_regions)}.</p>{Object.keys(metrics).length > 0 && !Array.isArray(data.metrics) && <Table headers={["Mesure", "TP", "FP", "FN", "Précision", "Rappel", "AP50", "AP50–95"]} rows={Object.entries(metrics).filter(([, item]) => typeof item === "object").map(([name, item]) => ({ label: name, values: [at(item, "tp"), at(item, "fp"), at(item, "fn"), percent(at(item, "precision")), percent(at(item, "recall")), percent(at(item, "map50")), percent(at(item, "map50_95"))] }))}/>}<p className="notice">Le réglage, le pilote Colab et le test indépendant sont des périmètres distincts. La présence d’un fichier ne qualifie pas automatiquement un modèle. Les SVG officiels sont des annotations synthétiques.</p></>;
}
function JudgeResults({ data }: { data: RecordValue }) {
  return <><p>{display(data.model)} · {display(data.completed)} / {display(data.case_count)} mini-dossiers synthétiques · juge hors ligne, passif.</p><Table headers={["Axe", "Accord", "Faux accords", "Faux rejets", "Indisponibles"]} rows={Object.entries(object(data.axes)).map(([name, item]) => ({ label: name, values: [percent(at(item, "agreement")), at(item, "false_approval"), at(item, "false_rejection"), at(item, "unavailable")] }))}/><p className="notice">Le juge ne décide jamais du paiement. Les faux accords doivent être lus séparément de l’accord global ({percent(data.mean_agreement)}).</p></>;
}
const panels = [
  { id: "audio", label: "Audio", match: (name: string) => name.startsWith("whisper-"), initial: "whisper-french-independent.json" },
  { id: "rag", label: "RAG", match: (name: string) => /contract-|bm25/.test(name), initial: "contract-ablation.json" },
  { id: "vision", label: "Vision", match: (name: string) => /vision|vehide|vlm|yolo11/.test(name), initial: "vehide-seg-tune-world.json" },
  { id: "judge", label: "Juge", match: (name: string) => name.startsWith("judge-"), initial: "judge-qwen2b.json" },
  { id: "all", label: "Tous les artefacts", match: () => true, initial: "holdout-protocol.json" },
];
function Artifact({ name, digest }: { name: string; digest: string }) {
  const query = useApi<RecordValue>("/api/research?file=" + encodeURIComponent(name));
  const data = object(query.data);
  return <><RequestError error={query.error} retry={() => void query.refetch()}/>{query.isPending && <Pending/>}{query.data && <section className="case-section">
    <div className="section-title"><h3>{name}</h3><a className="text-link" href={"/api/research?file=" + encodeURIComponent(name)} download={name}>Télécharger le JSON</a></div>
    <p className="artifact-digest">SHA-256 : {digest}</p><p className="subtle">Mode déclaré : {display(data.mode)} · corpus : {display(data.input_kind ?? data.data_scope ?? data.scope)}.</p>
    {name === "whisper-french-independent.json" ? <AudioResults data={data}/> : name === "contract-ablation.json" ? <RagResults data={data}/> : name.startsWith("judge-") ? <JudgeResults data={data}/> : /seg-tune-|yolo11-(?:test|tune|qualification)/.test(name) ? <VisionResults data={data}/> : <Empty>Le protocole et les résultats de cette expérience figurent dans le JSON ci-dessous.</Empty>}
    <details><summary>Protocole et résultats JSON complets</summary><pre className="document-text">{JSON.stringify(data, null, 2)}</pre></details>
  </section>}</>;
}
export function ResearchLab() {
  const query = useApi<Manifest>("/api/research", 30000);
  const [panel, setPanel] = useState("audio");
  const [chosen, setChosen] = useState("");
  const current = panels.find(item => item.id === panel)!;
  const files = (query.data?.files ?? []).filter(file => current.match(file.name));
  const jsons = files.filter(file => file.name.endsWith(".json"));
  const name = jsons.some(file => file.name === chosen) ? chosen : jsons.find(file => file.name === current.initial)?.name ?? jsons[0]?.name;
  const selected = jsons.find(file => file.name === name);
  const independent = query.data?.files.filter(file => /^yolo11-(test|qualification).*\.json$/.test(file.name)) ?? [];
  return <section className="research-lab"><h2>Campagnes complémentaires</h2><p>Fichiers publics lus sur le serveur. Ces mesures restent distinctes du moteur historique gelé.</p><p className="notice">{independent.length ? "Artefact de test ou qualification reçu : consulter son corpus, son protocole et ses limites dans Vision." : "Qualification YOLO11-seg sur 470 photos indépendantes : résultats définitifs en attente."}</p>
    <div className="form-toolbar" role="group" aria-label="Campagnes d’évaluation">{panels.map(item => <button className="text-button" key={item.id} aria-pressed={panel === item.id} onClick={() => { setPanel(item.id); setChosen(""); }}>{item.label}</button>)}</div>
    <RequestError error={query.error} retry={() => void query.refetch()}/>{query.isPending && <Pending/>}
    {jsons.length > 0 && <label>Expérience<select value={name ?? ""} onChange={event => setChosen(event.target.value)}>{jsons.map(file => <option key={file.name}>{file.name}</option>)}</select></label>}
    {selected && <Artifact key={selected.name + selected.sha256} name={selected.name} digest={selected.sha256}/>}
    <div className="artifact-downloads">{files.filter(file => file.name.endsWith(".csv")).map(file => <a className="text-link" key={file.name} href={"/api/research?file=" + encodeURIComponent(file.name)} download={file.name}>{file.name} · CSV</a>)}</div>
    {query.data && !files.length && <Empty>Aucun agrégat publié dans cette campagne.</Empty>}
  </section>;
}

