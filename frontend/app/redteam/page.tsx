import { PageHeading } from "@/components/ui/primitives";
import { RedTeamLab } from "@/components/data/labs";
export default function RedTeamPage() {
  return <><PageHeading eyebrow="04 / RED TEAM LAB" title="Mettre la méthode à l’épreuve." description="Vérifier ce qui se passe quand une pièce est piégée, une référence inventée ou un modèle indisponible."/><RedTeamLab/></>;
}
