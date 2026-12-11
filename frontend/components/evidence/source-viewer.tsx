"use client";
/* eslint-disable @next/next/no-img-element -- Blob source previews must preserve original pixels without an optimizer. */
import { useEffect, useRef, useState } from "react";
import { type Model, versionPath } from "@/lib/api";
import { useApi } from "@/lib/queries";
import { Empty, Pending, RequestError } from "@/components/data/shared";

function BinarySource({ source }: { source: Model<"SourceView"> }) {
  const [url, setUrl] = useState("");
  const audio = useRef<HTMLAudioElement>(null);
  const mime = source.mime_type;
  const allowed = ["application/pdf", "image/png", "image/jpeg", "image/svg+xml", "audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp3", "audio/flac", "audio/ogg", "audio/webm", "audio/mp4", "audio/x-m4a"];
  const supported = allowed.includes(mime);
  useEffect(() => {
    if (!source.content_base64 || !supported) return;
    const bytes = Uint8Array.from(atob(source.content_base64), character => character.charCodeAt(0));
    const blob = URL.createObjectURL(new Blob([bytes], { type: mime }));
    // Blob construction is asynchronous UI state; revoke each source on version change.
    const timer = setTimeout(() => setUrl(blob), 0);
    return () => { clearTimeout(timer); URL.revokeObjectURL(blob); };
  }, [source, mime, supported]);
  if (!supported) return <Empty>Aperçu binaire non pris en charge : {mime}. Le texte extrait reste consultable.</Empty>;
  if (!url) return <Pending>Ouverture de la pièce…</Pending>;
  if (mime.startsWith("image/")) return <div className="original-image"><span className="subtle">Source originale · zoom via ouverture séparée</span>{/* SVG displayed as image, never injected as HTML. */}<img src={url} alt={"Pièce source " + source.source_ref}/><a className="text-link" href={url} target="_blank" rel="noreferrer">Ouvrir l’image originale</a></div>;
  if (mime.startsWith("audio/")) return <div><audio ref={audio} controls src={url} onLoadedMetadata={() => { if (audio.current && source.start_seconds != null) audio.current.currentTime = source.start_seconds; }}/><p className="subtle">Segment : {source.start_seconds ?? "—"} à {source.end_seconds ?? "—"} secondes.</p></div>;
  return <><iframe className="pdf-preview" title="Document PDF source" sandbox="" src={url + "#page=" + (source.page ?? 1)}/><a className="text-link" href={url} download="piece-source.pdf">Télécharger le PDF</a></>;
}

export function SourceViewer({ claimId, evidenceId, version, onClose }: { claimId: string; evidenceId: string; version: number; onClose: () => void }) {
  const query = useApi<Model<"SourceView">>(versionPath(claimId, "evidence/" + encodeURIComponent(evidenceId) + "/source", version));
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => { const previous = document.activeElement; close.current?.focus(); return () => { if (previous instanceof HTMLElement && previous.isConnected) previous.focus(); }; }, []);
  return <aside className="source-drawer" aria-label="Source de la preuve" onKeyDown={event => { if (event.key === "Escape") onClose(); }}>
    <div className="section-title"><h2>La pièce source</h2><button className="text-button" ref={close} onClick={onClose}>Fermer la source</button></div>
    <p className="source-id">{evidenceId}</p>
    {query.isPending && <Pending/>}<RequestError error={query.error} retry={() => void query.refetch()}/>
    {query.data && <><p className="subtle">Version {query.data.version} · {query.data.mime_type} · {query.data.source_ref}{query.data.page ? " · Page " + query.data.page : ""}</p>{query.data.content_base64 && <BinarySource source={query.data}/>}
      {query.data.text && <pre className="document-text">{query.data.text}</pre>}
      {!query.data.content_base64 && !query.data.text && <Empty>Aucun contenu d’aperçu disponible.</Empty>}
      {(query.data.limits ?? []).map((limit, index) => <p className="notice" key={index}>{limit}</p>)}
    </>}
  </aside>;
}
