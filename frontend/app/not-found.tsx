import Link from "next/link";
import { Panel } from "@/components/ui/primitives";
export default function NotFound() { return <Panel><div className="empty-state"><h1>Page introuvable</h1><p className="muted">Ce lien ne correspond à aucun espace disponible.</p><Link className="button" href="/claims">Retour aux dossiers</Link></div></Panel>; }

