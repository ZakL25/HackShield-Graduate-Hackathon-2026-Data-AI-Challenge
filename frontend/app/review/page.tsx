import { PageHeading, Panel, UnavailableState } from "@/components/ui/primitives";
export default function ReviewPage() {
  return <><PageHeading eyebrow="03 / REVUE HUMAINE" title="Les points à trancher." description="Clarifier une pièce manquante, résoudre une contradiction ou approfondir un signal."/>
    <div className="review-categories"><div><span className="review-marker"/><h2>À clarifier</h2><p>Pièces incomplètes et informations incertaines.</p></div><div><span className="review-marker investigation"/><h2>À investiguer</h2><p>Signaux nécessitant une revue fraude, sans accusation automatique.</p></div></div>
    <Panel><UnavailableState title="La file de revue attend les dossiers.">Les interventions, corrections justifiées et nouvelles pièces seront reliées au Replay. Les originaux seront conservés ; chaque correction créera une nouvelle version.</UnavailableState></Panel></>;
}
