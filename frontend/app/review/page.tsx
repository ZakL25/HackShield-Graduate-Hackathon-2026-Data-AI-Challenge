import { PageHeading } from "@/components/ui/primitives";
import { ClaimsCatalogue } from "@/components/claims/catalogue";
export default function ReviewPage() {
  return <><PageHeading eyebrow="03 / REVUE HUMAINE" title="Les points à trancher." description="Clarifier une pièce manquante, résoudre une contradiction ou approfondir un signal."/><p className="notice">Les corrections documentées sont accessibles dans l’onglet Décision de chaque dossier. Les originaux restent conservés et chaque intervention publie une nouvelle version.</p><ClaimsCatalogue review/></>;
}
