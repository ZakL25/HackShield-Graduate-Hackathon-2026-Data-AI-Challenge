"use client";
import { useEffect, useRef, useState } from "react";
import { type Model, versionPath } from "@/lib/api";
import { useApi } from "@/lib/queries";
import { Empty, Pending, RequestError } from "@/components/data/shared";
import { ImageInspector } from "./image-inspector";
import { AudioPlayer } from "./audio-player";

function BinarySource({ source, extensions }: { source: Model<"SourceView">; extensions?: Model<"ExtensionReport"> }) {
  const [url, setUrl] = useState("");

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
  if (mime.startsWith("image/")) {
    const reference = source.source_ref.split("#")[0];
    const regions = (extensions?.vision ?? []).filter(region => region.source_ref.split("#")[0] === reference);
    return <ImageInspector key={url} url={url} regions={regions} reference={source.source_ref}/>;
  }
  if (mime.startsWith("audio/")) return <AudioPlayer url={url} transcripts={(extensions?.audio ?? []).filter(transcript => transcript.document_id === source.document_id)} start={source.start_seconds}/>;
  return <><iframe className="pdf-preview" title="Document PDF source" sandbox="" src={url + "#page=" + (source.page ?? 1)}/><a className="text-link" href={url} download="piece-source.pdf">Télécharger le PDF</a></>;
}

export function SourceViewer({ claimId, evidenceId, version, onClose }: { claimId: string; evidenceId: string; version: number; onClose: () => void }) {
  const query = useApi<Model<"SourceView">>(versionPath(claimId, "evidence/" + encodeURIComponent(evidenceId) + "/source", version));
  const extensions = useApi<Model<"ExtensionReport">>(versionPath(claimId, "extensions", version));
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => { const previous = document.activeElement; close.current?.focus(); return () => { if (previous instanceof HTMLElement && previous.isConnected) previous.focus(); }; }, []);
  return <aside className="source-drawer" aria-label="Source de la preuve" onKeyDown={event => { if (event.key === "Escape") onClose(); }}>
    <div className="section-title"><h2>La pièce source</h2><button className="text-button" ref={close} onClick={onClose}>Fermer la source</button></div>
    <p className="source-id">{evidenceId}</p>
    {extensions.isPending && <Pending>Chargement des observations associées…</Pending>}<RequestError error={extensions.error} retry={() => void extensions.refetch()}/>
    {query.isPending && <Pending/>}<RequestError error={query.error} retry={() => void query.refetch()}/>
    {query.data && <><p className="subtle">Version {query.data.version} · {query.data.mime_type} · {query.data.source_ref}{query.data.page ? " · Page " + query.data.page : ""}</p>{query.data.content_base64 && <BinarySource source={query.data} extensions={extensions.data}/>}
      {query.data.text && <pre className="document-text">{query.data.text}</pre>}
      {!query.data.content_base64 && !query.data.text && <Empty>Aucun contenu d’aperçu disponible.</Empty>}
      {(query.data.limits ?? []).map((limit, index) => <p className="notice" key={index}>{limit}</p>)}
    </>}
  </aside>;
}
