import { AlertCircle, LoaderCircle } from "lucide-react";
import { cn } from "@/lib/utils";

export function Panel({ className, ...props }: React.HTMLAttributes<HTMLElement>) {
  return <section className={cn("panel", className)} {...props}/>;
}
export function PageHeading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) {
  return <div className="page-heading"><div><p className="eyebrow"><span className="index-square"/>{eyebrow}</p><h1>{title}</h1><p className="muted">{description}</p></div>{action}</div>;
}
export type StatusTone = "covered" | "review" | "declined" | "fraud" | "unknown" | "cache" | "simulation";
export function StatusBadge({ tone = "unknown", children }: { tone?: StatusTone; children: React.ReactNode }) {
  return <span className={cn("status-badge", "tone-" + tone)}><span className="status-dot"/>{children}</span>;
}
export function UnavailableState({ title = "En attente de connexion", children }: { title?: string; children: React.ReactNode }) {
  return <div className="empty-state"><span className="empty-reference">NOTE DE SERVICE / SOURCE NON CONNECTÉE</span><div className="empty-rule"/><h2>{title}</h2><p className="muted">{children}</p><StatusBadge>Indisponible</StatusBadge></div>;
}
export function LoadingState() {
  return <div className="empty-state" role="status"><LoaderCircle className="spin" size={25}/><p>Ouverture de l’espace de travail…</p></div>;
}
export function ErrorState({ retry }: { retry: () => void }) {
  return <div className="empty-state" role="alert"><AlertCircle size={25}/><h2>L’espace n’a pas pu être ouvert.</h2><p className="muted">Réessayez. Aucun résultat simulé ne remplacera cette erreur.</p><button className="button" onClick={retry}>Réessayer</button></div>;
}
