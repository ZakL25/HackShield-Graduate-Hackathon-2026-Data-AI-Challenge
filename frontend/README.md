# ClaimLens — frontend connecté

Next.js App Router, TypeScript et thème AXA. Le contrat partagé vient de
contracts/claimlens-openapi.json et les types sont générés dans lib/api-types.ts.
Le backend, ses règles et les contrats officiels ne sont pas modifiés par cette intégration.

## Lancement local

Laisser le backend ouvert sur 127.0.0.1:8000. Depuis la racine du dépôt :

```powershell
cd frontend
npm.cmd run dev
```

Ouvrir http://localhost:3000 (ou le port affiché).
Après les modifications de routes, arrêter l’ancien serveur frontend avec Ctrl+C et le relancer.

Par défaut, le navigateur appelle /api sur Next.js. Le relais serveur transmet les
requêtes REST, multipart et SSE au backend. Aucun secret n’est exposé au navigateur.
Aucun fichier .env.local n’est nécessaire pour cette configuration.

## Configuration

- CLAIMLENS_BACKEND_URL : URL serveur du backend ; défaut http://127.0.0.1:8000.
- NEXT_PUBLIC_API_BASE_URL : vide pour le relais de même origine. Une URL explicite
  active un accès direct depuis le navigateur et exige les origines CORS correspondantes.
- NEXT_PUBLIC_USE_FIXTURES=false : mode réel. true affiche une bannière et refuse les
  requêtes, car aucun jeu de réponses fictives n’est intégré à la démo.

Les variables NEXT_PUBLIC_* sont figées au build ; une modification exige une reconstruction.
CLAIMLENS_BACKEND_URL est lue côté serveur à chaque requête.

## Fonctions connectées

- Santé API et capacités configured/disabled, sans assimiler configuration et inférence réussie.
- Registre et indicateurs issus de l’API, recherche/routage/pagination.
- Import des quatre cas officiels ou déclaration JSON avec pièces TXT/PDF, images et audio.
- Analyse réelle, événements SSE nommés, déduplication par séquence et contrôle du run par polling.
- Décision avec couverture, routage, risque en points, franchise et montants nuls distincts de zéro.
- Preuves sourcées, provenance, confiance d’extraction et erreurs visibles.
- Aperçus originaux image/audio, texte extrait, aperçu PDF natif et téléchargement.
- Recherche contractuelle, scores et limites réellement fournis.
- Graphe constitué exclusivement des nœuds et relations du backend.
- Ajout d’une pièce, attente du run et nouvelle version publiée.
- Replay, diff et vérification serveur de la chaîne ; consultation des anciennes preuves.
- Simulation isolée, sans publication dans l’historique officiel.
- File de revue et correction justifiée avec expected_version et justificatif du dossier.
- Projet de courrier, références cliquables, copie, téléchargement texte et impression/PDF.
- Red Team : bouton relié au runner réel, filtre et résultats pass/fail/skipped.
- Évaluation : lecture des artefacts présents, effectifs et erreurs ; not_run reste non évalué.
- Export JSON complet du dossier.

## Limites vérifiées

Les capacités VLM, YOLO-World, SAM, Whisper, OCR et BGE sont désactivées dans
l’environnement testé. Les observations de vision des cas officiels proviennent des
annotations de leurs SVG, pas d’une inférence sur une vraie photo.

Pour SYN-002, l’ajout du devis supprime QUOTE_MISSING mais la photo officielle décrit
un pare-chocs intact. Le backend maintient human_review avec PHOTO_UNUSABLE.
Le Replay conserve ce résultat : l’interface ne force pas l’acceptation après un upload.

Les boîtes, masques, observations OCR et transcriptions retournés sont consultables
dans Preuves & médias. La superposition graphique des masques/boîtes, le surlignage
OCR par coordonnées et une navigation audio par segment ne sont pas encore réalisés.
Les scores BGE individuels et les conditions contractuelles structurées ne sont pas
exposés par ce contrat : aucune valeur de ce type n’est inventée.
L’évaluation avancée reste not_run si aucun artefact mesuré n’a été généré.
Les PDF sont affichés par le lecteur natif du navigateur ; aucun OCR client n’est annoncé.

## Vérifications exécutées

- npm run lint : réussi.
- npm run typecheck : réussi.
- npm run build : réussi.
- 10 scénarios navigateur d’intégration et de design réussis.
- 2 scénarios complémentaires réussis : Red Team réel et correction humaine/audit.

Les tests ont utilisé le backend local sur 8000, sans modèle externe, et des dossiers
synthétiques uniquement. Ils ont créé les quatre cas et ajouté des versions à SYN-002
et SYN-003. Les résultats contrôlés du Red Team ne constituent pas des mesures de
robustesse d’un VLM réel. Les 48 tests backend annoncés par A n’ont pas été réexécutés ici.
Docker et les modèles avancés n’ont pas été testés par B.

## Relancer les tests navigateur

Construire le frontend, puis ouvrir un terminal serveur :

```powershell
npm.cmd run build
npm.cmd run start -- --port 3100 --hostname 127.0.0.1
```

Dans un autre terminal, depuis frontend :

```powershell
npm.cmd run test:e2e
```

Microsoft Edge installé est utilisé. Les captures et traces restent dans test-results/
(ignoré par Git). Le backend doit être démarré.
Pour un état initial vierge, définir un nouveau CLAIMLENS_STATE_DIR avant de lancer
le backend ; conserver l’ancien audit. Les tests ajoutent des versions.
Le test de correction suppose que le montant déclaré de SYN-003 diffère encore du devis.

## Régénérer les types

```powershell
npm.cmd run api:generate
```

Les erreurs HTTP 404/409/413/422/501/502 sont visibles. Une panne ne déclenche jamais
un repli vers une fausse prédiction.

## Docker : coordination avec A

Le Dockerfile frontend utilise frontend/ comme contexte.
Pour le relais, passer NEXT_PUBLIC_API_BASE_URL vide au build et
CLAIMLENS_BACKEND_URL=http://backend:8000 au démarrage. Le navigateur reste sur
l’URL de l’hôte. L’accès direct existant via NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
reste possible avec le CORS adapté. A reste propriétaire de Compose et de la CI.

## Identité et actifs

Référence : https://brand.designsystem.axa.com/brand-identity-evolution-2025/
Source Sans 3 est hébergée localement, licence OFL incluse dans public/fonts/.
Logo AXA original : https://www.axa.com/images/logo.png?version=4.21.21
Le symbole ClaimLens et le favicon sont distincts du logo AXA.
Publico Headline, commerciale, n’est pas incluse ; titres et textes utilisent Source Sans 3.
La planche automobile interactive est une illustration SVG, pas une analyse.
