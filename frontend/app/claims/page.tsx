import { PageHeading, Panel, UnavailableState } from "@/components/ui/primitives";
export default function ClaimsPage() {
  return <><PageHeading eyebrow="02 / REGISTRE" title="Le registre des sinistres." description="Retrouver un dossier, réunir ses pièces et suivre son examen."/>
    <div className="dossier-register"><div className="register-columns" aria-hidden="true"><span>RÉFÉRENCE DU DOSSIER</span><span>COUVERTURE / REVUE</span><span>PIÈCES & VERSION</span></div>
      <Panel><UnavailableState title="Le registre n’est pas encore relié.">Le chargement des dossiers officiels et l’import seront disponibles après connexion à l’API. Aucun sinistre n’est présenté comme analysé.</UnavailableState></Panel>
    </div><div className="intake-guide"><span className="eyebrow">À RÉUNIR POUR L’EXAMEN</span><ol><li><span>01</span> La déclaration du sinistre</li><li><span>02</span> Les photographies et le devis</li><li><span>03</span> La police et ses garanties</li></ol></div></>;
}
