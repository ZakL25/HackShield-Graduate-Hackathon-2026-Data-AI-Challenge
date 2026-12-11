import { PageHeading } from "@/components/ui/primitives";
import { ClaimWorkspace } from "@/components/claim/workspace";
export default async function ClaimPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <><PageHeading eyebrow="ESPACE DOSSIER" title={id} description="Sources, analyse, décision et historique du dossier."/><div className="notice">Structure de l’espace dossier — existence et contenu du dossier non vérifiés tant que l’API n’est pas connectée.</div><ClaimWorkspace/></>;
}

