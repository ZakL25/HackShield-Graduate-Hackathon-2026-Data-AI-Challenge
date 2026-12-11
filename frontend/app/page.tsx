import Link from "next/link";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { ExpertisePlate } from "@/components/vehicle/expertise-plate";

const method = [
  { number: "01", title: "Rassembler", text: "Déclaration, photographies, devis et contrat : chaque pièce garde sa source." },
  { number: "02", title: "Confronter", text: "Recouper les faits. Distinguer une contradiction d’une information manquante." },
  { number: "03", title: "Motiver", text: "Relier la décision aux preuves et aux clauses. Laisser une trace de chaque révision." },
];

export default function Home() {
  return <>
    <section className="bureau-hero" aria-labelledby="bureau-title">
      <div className="hero-copy">
        <p className="eyebrow"><span className="index-square"/> LE BUREAU / SINISTRES AUTOMOBILES</p>
        <h1 id="bureau-title">Les faits d’abord.<br/><em>La décision ensuite.</em></h1>
        <p className="hero-intro">Un dossier se comprend pièce par pièce.<br/>Examinez les sources, confrontez les versions,<br className="desktop-break"/> puis décidez avec les éléments en main.</p>
        <Link href="/claims" className="button">Entrer dans les dossiers <ArrowUpRight size={18}/></Link>
        <span className="hero-caption">DÉCLARATION <span>/</span> DOMMAGES <span>/</span> CONTRAT</span>
      </div>
      <ExpertisePlate/>
    </section>
    <section className="register" aria-labelledby="register-title">
      <div className="register-heading"><div><span className="eyebrow">REGISTRE DE TRAVAIL</span><h2 id="register-title">Les dossiers sur le bureau<span className="accent">.</span></h2></div><Link href="/claims" className="text-link">Ouvrir le registre <ArrowRight size={17}/></Link></div>
      <div className="register-columns" aria-hidden="true"><span>RÉFÉRENCE / SINISTRE</span><span>POINT À EXAMINER</span><span>DERNIÈRE ÉTAPE</span></div>
      <div className="register-empty"><span className="register-symbol" aria-hidden="true">—</span><div><h3>Le registre attend sa première connexion.</h3><p>Les dossiers apparaîtront ici lorsque la source de données sera reliée.</p></div><span className="mono-note">AUCUN RÉSULTAT CHARGÉ</span></div>
    </section>
    <section className="method-strip" aria-label="Méthode d’examen"><div className="method-label">LE FIL<br/>DE L’EXAMEN <span aria-hidden="true">↘</span></div>{method.map(step => <div className="method-step" key={step.number}><span className="method-number">{step.number}</span><div><h3>{step.title}</h3><p>{step.text}</p></div></div>)}</section>
  </>;
}
