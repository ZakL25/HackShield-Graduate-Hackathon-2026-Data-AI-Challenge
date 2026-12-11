"use client";
import { useEffect, useState } from "react";
import { apiBase, claimPath, requestApi, type Model } from "@/lib/api";
import { Pending, RequestError } from "@/components/data/shared";

export function LiveRun({ claimId, runId, onPublished, onEvidence }: { claimId: string; runId: string; onPublished: (version: number) => void; onEvidence: (id: string) => void }) {
  const [run, setRun] = useState<Model<"RunDetails"> | null>(null);
  const [events, setEvents] = useState<Model<"RunEvent">[]>([]);
  const [transport, setTransport] = useState("SSE + contrôle périodique");
  const [error, setError] = useState<Error | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let disposed = false, terminal = false, polling = false;
    const stream = new EventSource(apiBase + claimPath(claimId) + "/events?run_id=" + encodeURIComponent(runId));
    const addEvents = (incoming: Model<"RunEvent">[]) => setEvents(current => {
      const map = new Map(current.map(event => [event.sequence, event]));
      incoming.filter(event => event.run_id === runId).forEach(event => map.set(event.sequence, event));
      return Array.from(map.values()).sort((a, b) => a.sequence - b.sequence);
    });
    function finish(version?: number | null) {
      if (terminal || disposed) return;
      terminal = true; stream.close(); clearInterval(timer);
      if (version != null) onPublished(version);
    }
    function message(event: MessageEvent, kind: string) {
      if (disposed) return;
      try {
        const data = JSON.parse(event.data) as Model<"RunEvent">;
        if (data.run_id !== runId || typeof data.sequence !== "number") throw new Error("Événement de run invalide.");
        addEvents([data]);
        if (kind === "done" && data.version != null) { setRun(current => current ? { ...current, status: "completed", version: data.version } : null); finish(data.version); }
        if (kind === "failed") { setRun(current => current ? { ...current, status: "failed", error: data.error } : null); setError(new Error(data.error?.message ?? data.summary)); finish(); }
      } catch { setError(new Error("Un événement reçu est invalide. Le suivi continue par contrôle du run.")); }
    }
    for (const kind of ["stage", "done", "failed"]) stream.addEventListener(kind, event => message(event as MessageEvent, kind));
    stream.onerror = () => { if (!disposed && !terminal) setTransport("Polling du run · SSE interrompu"); };
    async function poll() {
      if (disposed || terminal || polling) return;
      polling = true;
      try {
        const data = await requestApi<Model<"RunDetails">>(claimPath(claimId) + "/runs/" + encodeURIComponent(runId), { signal: controller.signal });
        if (disposed) return;
        setRun(data); addEvents(data.events); setError(null);
        if (data.status === "completed" && data.version != null) finish(data.version);
        if (data.status === "failed") { setError(new Error(data.error?.message ?? "L’analyse a échoué.")); finish(); }
      } catch (cause) { if (!disposed) setError(cause instanceof Error ? cause : new Error("Suivi indisponible.")); }
      finally { polling = false; }
    }
    const timer = setInterval(() => void poll(), 2000);
    void poll();
    return () => { disposed = true; stream.close(); clearInterval(timer); controller.abort(); };
  }, [claimId, runId, onPublished]);

  return <section className="run-monitor"><div className="section-title"><h2>Analyse en direct</h2><span>{run?.status ?? (events.some(event => event.version != null) ? "completed" : "Connexion au run")}</span></div><p className="subtle">Run {runId} · {transport}</p><RequestError error={error}/>
    {!events.length && !error && <Pending>En attente des événements réels…</Pending>}
    <ol className="run-events">{events.map(event => <li key={event.sequence}><span className="event-sequence">{event.sequence}</span><div><strong>{event.step}</strong><p>{event.summary}</p><div className="source-links">{event.evidence_ids?.map(id => <button key={id} className="text-button" onClick={() => onEvidence(id)}>Voir la preuve</button>)}</div></div><div><span className={"run-status run-status-" + event.status}>{event.status}</span><small>{event.duration_ms == null ? "Durée non fournie" : event.duration_ms.toFixed(0) + " ms"}</small></div></li>)}</ol>
  </section>;
}
