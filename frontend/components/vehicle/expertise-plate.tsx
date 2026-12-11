"use client";

import { useState } from "react";

export function ExpertisePlate() {
  const [view, setView] = useState<"top" | "side">("top");
  return <figure className="expertise-plate">
    <div className="plate-topline"><span>REPÉRAGE AUTOMOBILE</span><span className="plate-reference">01 / CARROSSERIE</span></div>
    <div className="plate-views" role="group" aria-label="Vue du schéma de véhicule">
      <button aria-pressed={view === "top"} onClick={() => setView("top")}>Dessus</button>
      <button aria-pressed={view === "side"} onClick={() => setView("side")}>Profil</button>
    </div>
    <svg className="vehicle-drawing" viewBox="0 0 500 300" role="img" aria-label={view === "top" ? "Schéma illustratif d’une automobile vue du dessus" : "Schéma illustratif d’une automobile de profil"}>
      <defs><pattern id="technical-grid" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M 20 0 L 0 0 0 20" fill="none" stroke="currentColor" strokeWidth=".5" opacity=".12"/></pattern></defs>
      <rect width="500" height="300" fill="url(#technical-grid)"/>
      <g fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">
        <path d="M20 30v-10h10 M470 20h10v10 M480 270v10h-10 M30 280H20v-10" opacity=".5"/>
        {view === "top" ? <g>
          <path d="M135 110Q145 85 185 83H334Q367 85 377 111L386 139V175Q382 204 354 212H175Q145 210 135 188Z"/>
          <path d="M135 120Q116 121 115 139V173Q115 188 135 188 M377 119Q401 124 402 145V170Q400 187 379 190"/>
          <path d="M205 89 185 121V178L206 205 M316 89 341 122V177L316 205"/>
          <path d="M209 95H308L326 122H193Z M193 177H326L309 199H209Z"/>
          <path d="M197 128H326V171H197Z M258 129V170"/>
          <path d="M145 118H177 M144 183H177 M347 120H369 M347 183H369 M125 143V166 M391 142V168"/>
          <path d="M180 85V76H215V84 M180 212V220H215V212 M316 85V76H351V88 M316 211V220H351V212"/>
          <path d="M186 126L178 120 M186 178L178 185 M340 125L347 118 M340 179L347 186"/>
          <path d="M91 149h322" strokeDasharray="3 7" opacity=".3"/>
          <path d="M115 59V44H402V59 M115 49V39 M402 49V39" opacity=".4"/>
          <path d="M424 83h15v130h-15 M434 83h10 M434 213h10" opacity=".4"/>
        </g> : <g>
          <path d="M86 195V162Q91 143 135 137L181 99Q192 91 215 91H287Q311 94 338 130L394 144Q414 150 420 170V195H384 M329 195H186 M131 195H86"/>
          <circle cx="158" cy="193" r="27"/><circle cx="158" cy="193" r="15"/><circle cx="357" cy="193" r="27"/><circle cx="357" cy="193" r="15"/>
          <path d="M184 109L151 137H235V103H209Q195 103 184 109Z M246 103H284Q300 105 319 133H246Z"/>
          <path d="M235 145V189 M328 144V166 M203 151H218 M282 151H297 M97 155H119 M398 155H411 M93 181h25 M397 183h16"/>
          <path d="M81 235H424 M86 229v12 M420 229v12 M254 64v163" strokeDasharray="3 7" opacity=".35"/>
        </g>}
        <path d="M42 242h30 M57 227v30" strokeWidth="1" opacity=".5"/>
      </g>
      <g fill="currentColor" fontFamily="Source Sans 3, Arial, sans-serif" fontSize="9" letterSpacing="1">
        <text x="35" y="52">VÉHICULE</text>
        <text x="35" y="66" opacity=".65">VUE DE REPÉRAGE</text>
        <text x="35" y="289">FIG. {view === "top" ? "01 — VUE EN PLAN" : "02 — ÉLÉVATION LATÉRALE"}</text>
        {view === "top" && <><text x="100" y="158" transform="rotate(-90 100 158)" opacity=".6">AVANT</text><text x="416" y="177" transform="rotate(-90 416 177)" opacity=".6">ARRIÈRE</text></>}
      </g>
    </svg>
    <figcaption><span className="plate-cross" aria-hidden="true">+</span> Schéma de repérage · aucune analyse de dommage</figcaption>
  </figure>;
}
