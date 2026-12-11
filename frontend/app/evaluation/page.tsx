import { PageHeading, Panel, UnavailableState } from "@/components/ui/primitives";
export default function EvaluationPage() {
  return <><PageHeading eyebrow="05 / ÉVALUATION" title="Le bilan des analyses." description="Lire les résultats avec leurs effectifs, leurs erreurs et leurs limites."/>
    <div className="evaluation-index"><span>01 / DOSSIERS OFFICIELS</span><span>02 / JEU RÉSERVÉ</span><span>03 / QUALITÉ DES PREUVES</span></div>
    <Panel><UnavailableState title="Le bilan reste à mesurer.">Les métriques seront issues des scripts exécutés. Les illustrations SVG et les photos, le cache et l’inférence réelle seront distingués. Le jeu de 200 dossiers ne sera affiché qu’après son évaluation réelle.</UnavailableState></Panel></>;
}
