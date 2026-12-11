"""Generate the public delivery report from existing aggregates; never runs an evaluation.
Usage: python report/generate_report.py (requires reportlab and fonttools[woff]).
"""
import hashlib
import json
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
from fontTools.ttLib import TTFont as FontToolsFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "report"
BLUE = colors.HexColor("#00008F")
RED = colors.HexColor("#FF1721")
temp = Path(tempfile.mkdtemp(prefix="claimlens-report-"))
font = FontToolsFont(ROOT / "frontend/public/fonts/source-sans-3-vf.woff2")
for weight, name in [(400, "ClaimSans"), (600, "ClaimSansBold")]:
    instance = instantiateVariableFont(font, {"wght": weight}, inplace=False)
    instance.flavor = None
    target = temp / (name + ".ttf")
    instance.save(target)
    pdfmetrics.registerFont(TTFont(name, str(target)))
pdfmetrics.registerFontFamily("ClaimSans", normal="ClaimSans", bold="ClaimSansBold", italic="ClaimSans", boldItalic="ClaimSansBold")
styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="Body", fontName="ClaimSans", fontSize=10.5, leading=14.4, spaceAfter=8))
styles.add(ParagraphStyle(name="TitleA", fontName="ClaimSansBold", fontSize=32, leading=34, textColor=BLUE, spaceAfter=16))
styles.add(ParagraphStyle(name="SectionA", fontName="ClaimSansBold", fontSize=19, leading=23, textColor=BLUE, spaceAfter=12))
styles.add(ParagraphStyle(name="SmallA", fontName="ClaimSans", fontSize=8, leading=10.3, spaceAfter=7))
styles.add(ParagraphStyle(name="CellA", fontName="ClaimSans", fontSize=9.1, leading=11.5))
styles.add(ParagraphStyle(name="KickerA", fontName="ClaimSansBold", fontSize=9, leading=12, textColor=RED, spaceAfter=10))
story = []
def p(text, style="Body"):
    story.append(Paragraph(text, styles[style]))
def title(kicker, text):
    p(kicker, "KickerA")
    p(text, "SectionA")
def table(headers, rows, widths):
    content = [[Paragraph(escape(str(v)), styles["CellA"]) for v in row] for row in [headers] + rows]
    t = Table(content, colWidths=[w * mm for w in widths], repeatRows=1, hAlign=TA_LEFT)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeff")), ("LINEBELOW", (0, 0), (-1, 0), 1, BLUE), ("LINEBELOW", (0, 1), (-1, -1), .3, colors.HexColor("#ccccdd")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story.extend([t, Spacer(1, 5 * mm)])
def data(name):
    return json.loads((ROOT / "results" / name).read_text(encoding="utf-8-sig"))
def pct(v):
    return "N/A" if v is None else f"{100 * v:.2f} %"
def ms(v):
    return "N/A" if v is None else f"{v / 1000:.2f} s"
def page():
    story.append(PageBreak())
metrics = data("metrics.json")
group = metrics["groups"][0]
audio = data("whisper-french-independent.json")
rag = data("contract-ablation.json")
manifest = [{"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in sorted((ROOT / "results").iterdir()) if path.suffix in {".json", ".csv"}]
(OUT / "sources-sha256.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
checks_path = OUT / "verification.json"
checks = json.loads(checks_path.read_text(encoding="utf-8-sig")) if checks_path.exists() else {"frontend": "En cours", "backend": "68 tests annoncés par le contributeur V2 ; vérification locale en attente", "docker": "Vérification locale en attente"}

p("AXA HACKSHIELD / 11 DÉCEMBRE 2026", "KickerA")
p("ClaimLens", "TitleA")
p("Chaque décision retrouve ses preuves.", "SectionA")
p("<b>Overfitting Club</b><br/>Zakaria Abderrahmane LAABID<br/>Hala BENRHERBAL")
p("Prototype local de tri et d’arbitrage de sinistres automobiles. Une enquête structurée relie pièces, constats, clauses, contradictions et décisions, avec revue humaine et historique consultable.")
p("01 / ARCHITECTURE", "KickerA")
table(["Couche", "Responsabilité"], [
("Next.js / React / TypeScript", "Bureau AXA, dossiers, SSE, graphe React Flow, Replay, simulation, corrections, courrier, évaluation. Types issus du snapshot OpenAPI."),
("Relais serveur Next.js", "REST, multipart et flux SSE vers FastAPI ; URL backend privée. Un lecteur distinct sert les agrégats publics JSON/CSV avec SHA-256."),
("FastAPI + spécialistes", "Pièces et extractions optionnelles : OCR, audio, vision, recherche contractuelle. Validation Pydantic et provenance commune."),
("EvidenceStore → arbitre", "Le cœur déterministe reçoit des preuves validées, pas les pièces brutes. Couverture, routage et risque sont trois sorties distinctes."),
("SQLite + versions", "Pièces conservées et versions publiées. Le serveur vérifie la chaîne. Une tête conservée ailleurs serait nécessaire contre une réécriture complète.")
], [48, 120])
p("Modification du starter : application web complète, API et persistance, extraction optionnelle, règles citées, audit versionné, campagnes mesurées. L’intégration frontend V2 conserve le moteur et l’OpenAPI du backend 400121c.", "SmallA")
p("Dépôt : <link href='https://github.com/ZakL25/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge'>fork GitHub de l’équipe</link>. Développement : claimlens/frontend. Le responsable humain fusionne la livraison dans BRANCH_Overfitting-Club.", "SmallA")
page()

title("02 / PARCOURS ET PREUVES", "Du dossier à une décision consultable")
p("L’import crée un dossier ; l’analyse publie un run puis une nouvelle version. Les étapes viennent des événements SSE nommés stage/done/failed. Un contrôle du run prend le relais en cas d’interruption. Les vues de décision, preuves et sources utilisent la même version.")
table(["Cas officiel synthétique", "Comportement attendu et vérifié par les tests d’interface"], [
("CLM-SYN-001", "Couvert, automatique, risque faible ; montant 1 550 EUR après franchise ; C-01 et C-05. Ouvrir une citation, le graphe et le courrier."),
("CLM-SYN-002", "Revue humaine, devis absent, C-03. Ajouter le devis enlève QUOTE_MISSING ; PHOTO_UNUSABLE reste car le SVG officiel décrit un pare-chocs intact. Aucune acceptation forcée."),
("CLM-SYN-003", "Contradictions matérielles ; revue fraude, C-04. Le score est un indice heuristique non calibré. Une simulation ne publie aucune version."),
("CLM-SYN-004", "Non couvert avec C-02 ; risque faible et montant non déterminé, distinct de zéro.")
], [44, 124])
p("<b>Ce qui différencie l’outil.</b> La carte expose les relations réellement reçues ; le Replay permet de revenir aux pièces d’une version ; la correction humaine requiert un justificatif et une version attendue. Chaque demande de pièce précise le blocage. Le courrier est un projet à relire.")
p("<b>Inspection visuelle.</b> Original immuable, grille après orientation EXIF, boîtes pixel, masques RLE row-major validés, filtres par extracteur, comparaison, zoom et sélection de région. Si la géométrie est absente ou incohérente, elle n’est pas dessinée. Un score n’est pas une probabilité de dommage.")
p("<b>Documents et audio.</b> PDF natif et page source, texte extrait sûr, méthode et erreurs OCR visibles ; audio original, segments horodatés et navigation. Le contrat ne fournit pas de coordonnées de champs OCR : aucun surlignage spatial n’est inventé.")
p("Les SVG officiels et les tests doubles contrôlés vérifient l’intégration. Ils ne démontrent aucune performance perceptive sur des photographies réelles.", "SmallA")
page()

title("03 / ÉVALUATION HISTORIQUE", "200 dossiers synthétiques réservés")
p("Moteur gelé <b>87e8ab0</b>. Les prédictions et le protocole ont été figés avant la lecture des labels par le processus d’évaluation. Cette mesure historique n’est pas une nouvelle évaluation du backend V2. Source : results/metrics.json et holdout-protocol.json.")
table(["Mesure", "Résultat"], [
("Dossiers", str(metrics["evaluation_cases"])),
("Exactitude couverture / routage", pct(group["coverage_accuracy"]) + " / " + pct(group["route_accuracy"])),
("Revue humaine / revue fraude", pct(group["human_review_rate"]) + " / " + pct(group["fraud_review_rate"])),
("Suspect : précision / rappel / F1", " / ".join(pct(group[k]) for k in ["suspect_precision", "suspect_recall", "suspect_f1"])),
("Latence moyenne / médiane / P95", " / ".join(ms(group["latency"][k]) for k in ["mean_ms", "median_ms", "p95_ms"]))
], [84, 84])
p("<b>Lecture des erreurs.</b> Les 50 erreurs de couverture sont des cas attendus couverts restés indéterminés puis transmis à un humain. Le signal suspect high produit 50 TP, 150 TN, zéro FP et zéro FN sur ce jeu synthétique équilibré. Ce résultat ne mesure pas la fraude confirmée en production.")
p("<b>Extraction historique.</b> Formulaire : 400/400 champs. Devis TXT : 100/100. PDF scanné : 100/100. Clauses minimales : 150/200. Whisper tiny : 143/275 faits exacts, WER 15,45 %. Aucune estimation perceptive sur les 150 SVG réservés.")
p("Les erreurs d’extraction audio historiques incluent 75 erreurs de zone, 45 de montant et 12 de date. Les catégories d’erreurs exposent un effectif count ; compter leurs lignes fausserait le bilan.")
p("<b>Coûts.</b> Aucun appel externe facturable configuré pour cette campagne ; coût CPU et électrique non mesuré. Les mesures CPU proviennent du poste Intel i7-10610U, quatre cœurs / huit threads, sans CUDA. Les initialisations à froid et les exécutions concurrentes influencent les durées.")
meta = data("metamorphic.json")
p("En complément, la livraison V2 a exécuté " + str(len(meta["properties"])) + " propriétés métamorphiques sur " + str(sum(item["examples"] for item in meta["properties"])) + " exemples synthétiques, sans violation. Ces tests de comportement ne font pas partie des 200 dossiers historiques et ne mesurent pas la robustesse d’un modèle.")
p("Le laboratoire affiche les matrices avec référence en ligne et prédiction en colonne. Les résultats non exécutés restent non mesurés ; les nombres absents ne deviennent pas zéro.", "SmallA")
page()

title("04 / CAMPAGNES COMPLÉMENTAIRES", "Audio, contrat et juge hors ligne")
p("<b>Audio français.</b> 24 déclarations synthétiques Piper, 56 faits attendus, 16 champs absents. Même signal pour chaque checkpoint ; CPU int8. Le nouvel extracteur est comparé à l’ancien, indépendamment de la WER. Sources : whisper-french-independent.json / .csv.")
table(["Whisper", "WER", "Faits avant", "Faits après", "P95"], [
(name, pct(model["word_error_rate"]), str(model["extractors"]["baseline"]["correct_facts"]) + "/56", str(model["extractors"]["improved"]["correct_facts"]) + "/56", ms(model["latency"]["p95_ms"])) for name, model in audio["models"].items()
], [30, 30, 33, 35, 40])
p("Medium : une confusion 742 → 642 EUR et trois omissions. Zéro faux signal sur les 16 champs absents avec le nouvel extracteur. Ces chiffres n’établissent pas de précision sur des voix humaines bruitées.")
p("<b>Retrieval contractuel.</b> 20 requêtes publiques FR/EN, cinq clauses synthétiques. Encoder BGE-large-en-v1.5, reranker BGE-reranker-v2-m3. La similarité documentaire n’est pas l’applicabilité d’une clause.")
table(["Variante", "P@1", "R@3", "MRR", "Médiane"], [
(name, pct(item["subsets"]["all"]["precision_at_1"]), pct(item["subsets"]["all"]["recall_at_3"]), f'{item["subsets"]["all"]["mrr"]:.3f}', ms(item["query_latency"]["median_ms"])) for name, item in rag["variants"].items()
], [48, 28, 28, 26, 38])
p("<b>LLM-as-a-Judge.</b> Dix mini-dossiers synthétiques, quatre axes. Qwen3-VL 2B et Gemma 3 4B : 27/40 accords chacun. Qwen approuve les 40 critères, dont 13 faux accords ; Gemma détecte trois erreurs sur 13 et rejette aussi trois conclusions correctes. Le juge reste passif, hors arbitrage.")
p("Sources : contract-ablation.json/.csv, judge-qwen2b.json/.csv et judge-gemma4b.json/.csv. Les empreintes de tous les agrégats accompagnent ce rapport dans sources-sha256.json.", "SmallA")
page()

title("05 / VISION", "Des indices expérimentaux, sans surpromesse")
p("Le réglage VehiDE utilise 128 photos, 389 régions annotées et un protocole COCO. Il est distinct du premier essai historique sur 16 photos et du test indépendant de 470 photos.")
rows = []
for name, filename in [("YOLO-World / boîtes", "vehide-seg-tune-world.json"), ("ColCar / boîtes", "vehide-seg-tune-colcar.json")]:
    item = data(filename)["metrics"]["bbox_class_agnostic"]
    rows.append([name, f'{item["tp"]}/{item["fp"]}/{item["fn"]}', pct(item["precision"]), pct(item["recall"]), pct(item["map50"])])
item = data("vehide-seg-tune-colcar.json")["metrics"].get("segm_class_agnostic")
if item:
    rows.append(["ColCar / masques", f'{item["tp"]}/{item["fp"]}/{item["fn"]}', pct(item["precision"]), pct(item["recall"]), pct(item["map50"])])
table(["Réglage / méthode", "TP/FP/FN", "Précision", "Rappel", "AP50"], rows, [46, 34, 30, 28, 30])
p("Aucune photo négative confirmée dans ce réglage. Le chevauchement de l’entraînement ColCar avec le corpus n’est pas établi. Cette comparaison ne suffit pas à sélectionner un gagnant indépendant.")
p("<b>Pilote YOLO11-seg.</b> Entraînement Colab Tesla T4, 384 photos d’entraînement, 128 de réglage, deux époques. Il s’agit d’un contrôle de chaîne, non d’une qualification finale. Le smoke FastAPI sur photo réelle a produit une boîte et un masque, avec revue humaine ; l’agrégat publié n’inclut pas leur géométrie privée.")
p("<b>Qualification 470 photos : en attente.</b> L’Evaluation Lab accepte les agrégats publics yolo11-test*.json, yolo11-tune*.json et yolo11-qualification*.json/CSV. Vérifier split, empreinte des poids, sélection, seuils gelés, métriques et limites. Un fichier ajouté n’est jamais automatiquement marqué modèle approuvé.")
p("<b>VLM contextuel.</b> Sur quatre photos de réglage, Qwen termine trois réponses, nomme deux pièces et ne corrobore aucune catégorie de dommage. Gemma dépasse le délai sur les quatre photos et le témoin négatif. La position physique du véhicule n’est pas une preuve fiable d’arbitrage.")
p("Dans l’environnement local de l’intégration, les capacités optionnelles sont disabled. Le démarrage Docker minimal ne fournit ni poids privés ni serveur VLM. Pour une démonstration d’inférence, A configure les modèles selon VISION_GPU.md, puis redémarre le backend ; les mêmes composants afficheront les sorties réellement reçues.", "SmallA")
p("Améliorations : finaliser la qualification indépendante, mesurer l’audio humain, élargir les cas négatifs et calibrer les indices ; sécuriser les accès et ancrer la tête de chaîne avant tout usage hors prototype. Coordonnées personnelles à remettre séparément si demandées par les organisateurs.", "SmallA")
page()

title("06 / LIVRAISON ET LIMITES", "Exécuter, vérifier, présenter")
table(["Contrôle", "État consigné"], [(key, value) for key, value in checks.items()], [35, 133])
p("<b>Lancement.</b> À la racine : docker compose up --build -d --wait. Interface sur localhost:3000 et API sur 127.0.0.1:8000. BACKEND_PORT et FRONTEND_PORT permettent d’éviter les ports déjà occupés. Le frontend relaye vers backend:8000 ; les modèles restent optionnels. Le volume SQLite conserve l’audit.")
p("<b>Démo de six minutes.</b> 00:00 promesse ; 00:30 SYN-001 et citations ; 01:30 SYN-002, ajout du devis et Replay ; 03:00 SYN-003, contributions et simulation ; 04:00 SYN-004 puis Red Team ; 04:45 résultats, périmètres et limites. Le guide report/DEMO.md détaille chaque action.")
p("<b>Rejouer sans effacer.</b> Démarrer un projet Compose distinct avec -p claimlens-demo et des ports libres. Il crée son propre volume. Ou choisir un nouveau CLAIMLENS_STATE_DIR avant Uvicorn. Ne jamais réinitialiser l’audit officiel. Les tests d’intégration ajoutent des versions synthétiques.")
p("<b>Limites de livraison.</b> Service local sans authentification ; aucune mise en production d’assurance revendiquée. Incertitude visuelle et champs manquants restent explicites. Risque heuristique non calibré ; revue fraude n’est pas accusation. Le courrier requiert une validation humaine. L’interface ne fournit pas de surlignage OCR spatial sans coordonnées.")
p("<b>Sources et licences déclarées.</b> Données officielles synthétiques du kit ; VehiDE v1 (Kaggle, Apache-2.0 selon métadonnées éditeur). Ultralytics : AGPL-3.0 ou licence entreprise ; SAM : Apache-2.0 ; BGE et checkpoints faster-whisper : voir les fiches des modèles liées dans EVALUATION_FINALE.md et AUDIO_VISION_JUGE.md. Piper et ses voix ont leurs propres conditions. Aucun poids ou document privé distribué.")
p("Interface : Source Sans 3 (OFL, licence incluse), logo AXA original et marque ClaimLens distincte. Références : <link href='https://brand.designsystem.axa.com/brand-identity-evolution-2025/'>AXA Design System</link>, <link href='https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection'>VehiDE</link>, <link href='https://www.ultralytics.com/license'>Ultralytics</link>. Sources techniques : API_SPEC.md, FRONTEND_SYNC.md, EVALUATION_FINALE.md, AUDIO_VISION_JUGE.md, VISION_GPU.md.", "SmallA")

def footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(BLUE)
    canvas.line(20 * mm, 17 * mm, 190 * mm, 17 * mm)
    canvas.setFont("ClaimSans", 8)
    canvas.setFillColor(BLUE)
    canvas.drawString(20 * mm, 11 * mm, "CLAIMLENS / OVERFITTING CLUB / 11.12.2026")
    canvas.drawRightString(190 * mm, 11 * mm, str(doc.page))
    canvas.restoreState()

SimpleDocTemplate(str(OUT / "ClaimLens-rapport.pdf"), pagesize=(210 * mm, 297 * mm), rightMargin=20 * mm, leftMargin=20 * mm, topMargin=19 * mm, bottomMargin=24 * mm, title="ClaimLens - Overfitting Club", author="Zakaria Abderrahmane LAABID et Hala BENRHERBAL").build(story, onFirstPage=footer, onLaterPages=footer)
print(OUT / "ClaimLens-rapport.pdf")

