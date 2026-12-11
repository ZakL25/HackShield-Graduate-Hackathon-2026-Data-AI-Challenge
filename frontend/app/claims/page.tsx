import { PageHeading } from "@/components/ui/primitives";
import { ClaimsCatalogue } from "@/components/claims/catalogue";
export default function ClaimsPage() {
  return <><PageHeading eyebrow="02 / REGISTRE" title="Le registre des sinistres." description="Retrouver un dossier, réunir ses pièces et suivre son examen."/><ClaimsCatalogue/></>;
}
