# VeriClaim Hackathon

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## Application ClaimLens complète

Depuis la racine : `docker compose up --build -d --wait`. Interface sur
http://localhost:3000 ; API sur http://127.0.0.1:8000. Les variables FRONTEND_PORT
et BACKEND_PORT permettent d’utiliser d’autres ports. La configuration minimale
ne contient pas les poids optionnels. SQLite conserve son volume.

Pour le lancement sans Docker et les vérifications, lire
[le guide frontend](frontend/README.md). Le [scénario de démonstration](report/DEMO.md),
le [rapport PDF](report/ClaimLens-rapport.pdf) et le [bilan de vérification](report/verification.json)
décrivent les parcours et leurs limites.

## Lancer le backend ClaimLens

Depuis la racine du dépôt. Sous Windows avec PowerShell et Python 3.13 accessible via `python`.

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Sous Linux ou macOS.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Dans l’environnement virtuel, installer `backend/requirements-dev.txt` à la place de `backend/requirements.txt` pour exécuter pytest et Ruff.

L’API écoute en boucle locale. Le contrôle de démarrage est disponible sur `http://127.0.0.1:8000/api/health` et Swagger sur `http://127.0.0.1:8000/docs`. Le [contrat API](API_SPEC.md), le [snapshot OpenAPI](contracts/claimlens-openapi.json) et la [note de synchronisation frontend](FRONTEND_SYNC.md) décrivent la connexion au backend.

```text
python -m backend.claimlens.pipeline CLM-SYN-001
python -m backend.app.openapi
python -m pytest -q
docker compose up --build backend
```

SQLite conserve les pièces adressées par leur empreinte, les analyses et les versions. Pour choisir le dossier de persistance ou utiliser une nouvelle base de démonstration, renseigner `CLAIMLENS_STATE_DIR` avant le démarrage. Docker utilise son propre volume persistant. Démarrer un seul processus Uvicorn pour coordonner les analyses en cours et la récupération après redémarrage.

Les quatre cas de développement sont vérifiables dans [le relevé des parcours HTTP et SSE](results/claimlens-official-development.json), avec leurs citations et temps observés. La perception du parcours local s’appuie sur les annotations des SVG synthétiques. Le jeu réservé reste séparé. Le hachage vérifie la cohérence de la chaîne par rapport à ses empreintes enregistrées. La résistance à une réécriture intégrale demande une tête de chaîne conservée séparément.

Le backend lit les variables du processus Uvicorn. Le fichier `.env.example` en donne la liste. Les [extensions de vision, OCR, audio et recherche](backend/claimlens/extensions/README.md) détaillent les dépendances et l’activation des tests d’inférence. Un fournisseur VLM compatible OpenAI reçoit seulement les images qui lui sont confiées par la configuration locale. L’analyse facultative peut rester indisponible, ce qui apparaît dans le rapport et les événements. CairoSVG et la bibliothèque native Cairo sont facultatifs pour produire un raster à partir des SVG officiels. [Documentation et licence CairoSVG](https://cairosvg.org/documentation/)

Le démarrage ci-dessus utilise le moteur déterministe de livraison. Pour les déclarations françaises, `CLAIMLENS_WHISPER_MODEL` accepte un dossier de poids faster-whisper Medium et `CLAIMLENS_WHISPER_LANGUAGE=fr` fixe la langue. Small constitue l’alternative à latence réduite. Les [mesures audio](AUDIO_VISION_JUGE.md) et le [protocole de configuration et de qualification des poids YOLO11](VISION_GPU.md) donnent les artefacts et les commandes. Les poids et exports Colab résident dans `.claimlens-models/` ou dans un stockage privé hors dépôt.

La [qualification finale VehiDE](VISION_GPU.md#qualification-finale) couvre les photos réelles. La configuration vision de démonstration utilise les réglages gelés et un poids vérifié. Les quatre cas du catalogue sur SVG restent distincts. Le VLM guidé est opt-in et le juge intervient seulement dans l’évaluation hors ligne.

Pour la [plateforme multimodale CPU](DEPLOIEMENT_MULTIMODAL.md), configurer les poids avec `. .\scripts\Set-ClaimLensMultimodal.ps1`, puis lancer `docker compose -f docker-compose.yml -f compose.multimodal.yml up --build -d`. Le frontend utilise son relais Next.js et conserve ses ports configurables. Le [mode de secours Windows](DEPLOIEMENT_MULTIMODAL.md#secours-sous-windows) lance FastAPI et Next.js sur le poste avec les mêmes poids.

## Demarrage rapide

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

## Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

## Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



## Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

## Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.
