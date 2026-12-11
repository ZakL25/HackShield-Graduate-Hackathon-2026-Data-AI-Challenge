"use client";
/* eslint-disable @next/next/no-img-element -- Original Blob images must keep the backend EXIF presentation grid. */
import { useEffect, useRef, useState } from "react";
import { type Model } from "@/lib/api";
import { maskIssue, rleRectangles, validBox, type Dimensions } from "@/lib/geometry";

function MaskLayer({ mask, dimensions }: { mask: Model<"MaskGeometry">; dimensions: Dimensions }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [error, setError] = useState<string | null>(null);
  const issue = maskIssue(mask, dimensions);
  useEffect(() => {
    if (issue || !canvas.current) return;
    const target = canvas.current;
    const scale = Math.min(1, 1600 / Math.max(dimensions.width, dimensions.height));
    target.width = Math.max(1, Math.round(dimensions.width * scale));
    target.height = Math.max(1, Math.round(dimensions.height * scale));
    const context = target.getContext("2d");
    if (!context) return;
    context.clearRect(0, 0, target.width, target.height);
    context.fillStyle = "#00008f";
    try {
      for (const [x, y, width, height] of rleRectangles(mask)) context.fillRect(x * scale, y * scale, width * scale, height * scale);
    } catch (cause) {
      context.clearRect(0, 0, target.width, target.height);
      setTimeout(() => setError(cause instanceof Error ? cause.message : "Masque non affichable."), 0);
    }
  }, [mask, dimensions, issue]);
  if (issue || error) return <p className="mask-error" role="status">{issue || error}</p>;
  return <canvas ref={canvas} className="mask-layer" aria-label="Masque de segmentation prédit" style={{ opacity: .3 }}/>;
}

export function ImageInspector({ url, regions, reference }: { url: string; regions: Model<"ImageFinding">[]; reference: string }) {
  const [dimensions, setDimensions] = useState<Dimensions>({ width: 0, height: 0 });
  const [boxes, setBoxes] = useState(true);
  const [masks, setMasks] = useState(true);
  const [compare, setCompare] = useState(false);
  const [original, setOriginal] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [extractor, setExtractor] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number } | null>(null);
  const shown = regions.filter(region => !extractor || region.extractor === extractor);
  const selectedRegion = regions.find(region => region.evidence_id === selected);
  const issues = dimensions.width ? shown.flatMap(region => {
    const issues: string[] = [];
    if (region.bbox_xyxy_px && !validBox(region.bbox_xyxy_px, dimensions)) issues.push("Boîte hors de la grille source : non affichée.");
    if (region.mask) { const issue = maskIssue(region.mask, dimensions); if (issue) issues.push(issue); }
    return issues;
  }) : [];
  return <section className="image-inspector">
    <div className="form-toolbar inspection-tools"><button className="text-button" aria-pressed={original} onClick={() => setOriginal(!original)}>{original ? "Afficher les annotations" : "Voir l’original seul"}</button><label className="checkbox-label"><input type="checkbox" checked={boxes} onChange={event => setBoxes(event.target.checked)}/>Boîtes</label><label className="checkbox-label"><input type="checkbox" checked={masks} onChange={event => setMasks(event.target.checked)}/>Masques</label><label className="checkbox-label"><input type="checkbox" checked={compare} onChange={event => setCompare(event.target.checked)}/>Comparer</label></div>
    <div className="form-toolbar"><label>Extracteur<select value={extractor} onChange={event => setExtractor(event.target.value)}><option value="">Tous les extracteurs</option>{Array.from(new Set(regions.map(region => region.extractor))).map(name => <option key={name}>{name}</option>)}</select></label><button className="text-button" disabled={zoom <= 1} onClick={() => setZoom(Math.max(1, zoom - .5))}>Zoom −</button><span className="subtle">{Math.round(zoom * 100)} %</span><button className="text-button" disabled={zoom >= 4} onClick={() => setZoom(Math.min(4, zoom + .5))}>Zoom +</button></div>
    <div className={compare ? "image-comparison" : ""}>
      {compare && <figure><figcaption>Original immuable</figcaption><img className="comparison-original" src={url} alt="Original sans annotation" style={{ imageOrientation: "from-image" }}/></figure>}
      <div className="image-viewport" tabIndex={0} aria-label="Image inspectable, zoom et déplacement" onPointerDown={event => { if (zoom <= 1 || (event.target as Element).closest("[data-region]")) return; drag.current = { x: event.clientX, y: event.clientY, left: event.currentTarget.scrollLeft, top: event.currentTarget.scrollTop }; event.currentTarget.setPointerCapture(event.pointerId); }} onPointerMove={event => { if (!drag.current) return; event.currentTarget.scrollLeft = drag.current.left - (event.clientX - drag.current.x); event.currentTarget.scrollTop = drag.current.top - (event.clientY - drag.current.y); }} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}>
        <div className="image-grid" style={{ width: zoom * 100 + "%" }}>
          <img src={url} alt={"Pièce source " + reference} style={{ imageOrientation: "from-image" }} onLoad={event => setDimensions({ width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight })}/>
          {!original && masks && dimensions.width > 0 && shown.filter(region => region.mask && !maskIssue(region.mask, dimensions)).map(region => <MaskLayer key={region.evidence_id + region.extractor} mask={region.mask!} dimensions={dimensions}/>)}
          {!original && boxes && dimensions.width > 0 && <svg className="box-layer" viewBox={"0 0 " + dimensions.width + " " + dimensions.height} aria-label="Régions détectées">{shown.filter(region => validBox(region.bbox_xyxy_px, dimensions)).map((region, index) => {
            const [x1, y1, x2, y2] = region.bbox_xyxy_px!;
            return <g key={region.evidence_id + index} data-region="true" role="button" tabIndex={0} aria-label={"Inspecter la région " + (index + 1)} onClick={() => setSelected(region.evidence_id)} onKeyDown={event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setSelected(region.evidence_id); } }}><rect x={x1} y={y1} width={x2-x1} height={y2-y1} fill={selected === region.evidence_id ? "#ff172122" : "transparent"} stroke={selected === region.evidence_id ? "#ff1721" : "#00008f"} strokeWidth={2} vectorEffect="non-scaling-stroke"/><title>{region.category ?? "Région"} · {region.extractor} · {region.score.toFixed(2)}</title></g>;
          })}</svg>}
        </div>
      </div>
    </div>
    <p className="subtle">Grille affichée après orientation EXIF : {dimensions.width || "—"} × {dimensions.height || "—"} px. Masques en bleu ; région sélectionnée en rouge. Les scores ne sont pas calibrés.</p>
    {!regions.some(region => region.bbox_xyxy_px || region.mask) && <p className="notice">Aucune boîte ni aucun masque fournis pour cette source. L’image originale reste consultable.</p>}
    {Array.from(new Set(issues)).map(issue => <p key={issue} className="notice">{issue}</p>)}
    <div className="region-list">{shown.map((region, index) => <button className="region-selector" key={region.evidence_id + index} aria-pressed={selected === region.evidence_id} onClick={() => setSelected(region.evidence_id)}><strong>{region.category ?? "Observation"}</strong><span>{region.extractor} · {region.score.toFixed(2)}</span></button>)}</div>
    {selectedRegion && <article className="finding"><h3>{selectedRegion.category ?? "Observation visuelle"}</h3><p>{selectedRegion.extractor} · {selectedRegion.model_id ?? "Modèle non renseigné"} · {selectedRegion.input_kind}</p><p>Gravité : {selectedRegion.severity ?? "Non renseignée"} · score {selectedRegion.score.toFixed(2)} ({selectedRegion.score_type ?? "non calibré"})</p><small>Preuve : {selectedRegion.evidence_id}</small><p className="subtle">Liens fournis : {selectedRegion.related_evidence_ids.join(", ") || "Aucun accord intermodèle déclaré"}</p>{selectedRegion.limits.map(limit => <p className="notice" key={limit}>{limit}</p>)}</article>}
    <a className="text-link" href={url} target="_blank" rel="noreferrer">Ouvrir l’original</a>
  </section>;
}
