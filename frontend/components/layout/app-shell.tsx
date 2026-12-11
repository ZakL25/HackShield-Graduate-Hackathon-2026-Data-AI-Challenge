"use client";

import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { useState } from "react";
import { ArrowUpRight, Menu, Moon, Sun, X } from "lucide-react";
import { StatusBadge } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";

const navigation = [
  { href: "/", label: "Bureau" },
  { href: "/claims", label: "Dossiers" },
  { href: "/review", label: "Revue humaine" },
  { href: "/redteam", label: "Red Team Lab" },
  { href: "/evaluation", label: "Évaluation" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { setTheme } = useTheme();
  const [menuOpen, setMenuOpen] = useState(false);
  const active = navigation.find(item => item.href === "/" ? pathname === "/" : pathname === item.href || pathname.startsWith(item.href + "/"));

  return <div className="app-shell">
    <a className="skip-link" href="#main-content">Aller au contenu</a>
    <header className="masthead" onKeyDown={event => { if (event.key === "Escape") setMenuOpen(false); }}>
      <div className="brand-row">
        <Link href="/" className="brand" onClick={() => setMenuOpen(false)} aria-label="ClaimLens — accueil">
          <span className="brand-mark" aria-hidden="true"><span /></span>
          <span className="brand-word">Claim<span>Lens</span></span>
        </Link>
        <span className="brand-caption">BUREAU D’EXPERTISE<br />SINISTRES AUTOMOBILES</span>
        <div className="masthead-tools">
          <div className="event-signature"><Image src="/brand/axa-logo.png" width={44} height={44} alt="AXA" priority/><span>HackShield 2026<small>Prototype · Overfitting Club</small></span></div>
          <div className="theme-actions">
            <button className="icon-button" onClick={() => setTheme("light")} aria-label="Activer le thème clair"><Sun size={16}/></button>
            <button className="icon-button" onClick={() => setTheme("dark")} aria-label="Activer le thème sombre"><Moon size={16}/></button>
          </div>
          <button className="icon-button mobile-menu" onClick={() => setMenuOpen(!menuOpen)} aria-label={menuOpen ? "Fermer le menu" : "Ouvrir le menu"} aria-expanded={menuOpen} aria-controls="main-navigation">{menuOpen ? <X size={21}/> : <Menu size={21}/>}</button>
        </div>
      </div>
      <div className="navigation-row">
        <nav id="main-navigation" className={cn("main-nav", menuOpen && "nav-open")} aria-label="Navigation principale">
          {navigation.map(({href, label}, index) => {
            const selected = href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(href + "/");
            return <Link key={href} href={href} className={cn("nav-item", selected && "nav-active")} aria-current={selected ? "page" : undefined} onClick={() => setMenuOpen(false)}><span className="nav-number" aria-hidden="true">0{index + 1}</span><span>{label}</span></Link>;
          })}
        </nav>
        <span className="connection-status"><span className="connection-dot"/>Source de données non connectée</span>
      </div>
    </header>
    <div className="workspace">
      {process.env.NEXT_PUBLIC_USE_FIXTURES === "true" && <div className="fixture-banner" role="status"><StatusBadge tone="simulation">Mode développement</StatusBadge> Fixtures demandées, non chargées : contrat OpenAPI requis.</div>}
      <div className="location-line"><span>CL / {active?.label ?? "Dossier"}</span><span>OVERFITTING CLUB</span></div>
      <main id="main-content" tabIndex={-1}>{children}</main>
      <footer className="workspace-footer"><span>CLAIMLENS <span className="footer-separator">/</span> AXA HACKSHIELD 2026 · PROTOTYPE ÉQUIPE</span><span className="footer-motto">Un fait. Une source. Une décision.</span><Link href="/review">Revue humaine <ArrowUpRight size={13}/></Link></footer>
    </div>
  </div>;
}
