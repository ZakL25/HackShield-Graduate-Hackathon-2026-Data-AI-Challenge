import { PageHeading } from "@/components/ui/primitives";
import { EvaluationLab } from "@/components/data/labs";
export default function EvaluationPage() {
  return <><PageHeading eyebrow="05 / ÉVALUATION" title="Le bilan des analyses." description="Lire les résultats avec leurs effectifs, leurs erreurs et leurs limites."/><EvaluationLab/></>;
}
