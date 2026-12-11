import { PageHeading, Panel, UnavailableState } from "@/components/ui/primitives";
export default function RedTeamPage() {
  return <><PageHeading eyebrow="04 / RED TEAM LAB" title="Mettre la méthode à l’épreuve." description="Vérifier ce qui se passe quand une pièce est piégée, une référence inventée ou un modèle indisponible."/>
    <div className="register-columns" aria-hidden="true"><span>ÉPREUVE / SCÉNARIO</span><span>ATTENDU & OBSERVÉ</span><span>RÉSULTAT</span></div>
    <Panel><UnavailableState title="Aucune campagne exécutée.">Les résultats seront publiés après lancement réel des tests. Un test non lancé ne sera jamais présenté comme réussi.</UnavailableState></Panel></>;
}
