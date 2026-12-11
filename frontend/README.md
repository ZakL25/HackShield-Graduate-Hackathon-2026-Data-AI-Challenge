# ClaimLens — frontend intégré V2

Application Next.js App Router / TypeScript, thème AXA, API réelle FastAPI.
Le moteur backend et le contrat OpenAPI sont conservés. Les types sont générés
depuis contracts/claimlens-openapi.json.

## Démarrer
Depuis frontend, backend ouvert sur 127.0.0.1:8000 :
```powershell
npm.cmd ci
npm.cmd run build
npm.cmd run start
```
Ouvrir http://localhost:3000. Pour développer : npm.cmd run dev.
Le navigateur utilise /api sur Next.js : REST, multipart et SSE sont relayés.
Aucune clé côté navigateur et aucune bascule silencieuse vers des données fictives.

Depuis la racine pour les deux conteneurs :
```powershell
docker compose up --build -d --wait
docker compose ps
```
Interface http://localhost:3000, backend http://127.0.0.1:8000.
Arrêter d’abord les serveurs qui occupent ces ports ou définir FRONTEND_PORT et
BACKEND_PORT. Ne pas supprimer le volume persistant. Le Dockerfile frontend
utilise désormais **la racine du dépôt** comme contexte pour les agrégats publics.

## Configuration
- CLAIMLENS_BACKEND_URL : serveur FastAPI ; défaut http://127.0.0.1:8000,
  http://backend:8000 en Compose. Variable serveur lue à chaque requête.
- CLAIMLENS_RESULTS_DIR : répertoire serveur des agrégats publics ; défaut
  ../results depuis frontend ; /opt/claimlens/results en Compose.
- NEXT_PUBLIC_API_BASE_URL : vide pour le relais. URL explicite = accès navigateur
  direct au backend avec CORS adapté. Le lecteur d’agrégats reste sur Next.js.
- NEXT_PUBLIC_USE_FIXTURES=false : mode réel ; true refuse l’accès aux données
  et affiche le statut de développement. Aucune réponse fictive livrée.
Les variables NEXT_PUBLIC sont figées au build.

## Parcours
Registre et indicateurs réels, import cas officiel ou déclaration JSON et pièces,
analyse SSE avec repli sur le run, décision citée, Evidence Graph, recherche
contractuelle, pièces demandées, Replay/diff/chaîne, What-if sans publication,
corrections humaines avec expected_version et justificatif, export JSON,
courrier copiable/téléchargeable/imprimable.

Le visualiseur affiche l’original versionné, les boîtes pixel et masques RLE réels
sur la grille EXIF, couches indépendantes, comparaison, zoom/déplacement,
sélection de région, modèle et limites. Une géométrie invalide n’est pas dessinée.
Le lecteur audio permet la navigation par segments Whisper. PDF natif, page source
et texte extrait ; aucune coordonnée de champ OCR n’est exposée par le contrat.

## Evaluation Lab
L’API FastAPI sert l’historique gelé de 200 dossiers synthétiques (87e8ab0).
La route frontend /api/research sert uniquement une liste autorisée de fichiers
publics de results/, avec SHA-256 et téléchargements JSON/CSV. Elle ne fait
pas partie de l’OpenAPI backend, ne lance aucune inférence et ne lit pas les labels
privés. Matrices, tableau et graphique audio utilisent les valeurs publiées.
Audio 24 clips, RAG 20 requêtes, juge 10 mini-dossiers et réglage vision 128 photos
restent séparés. Les nouveaux agrégats yolo11-test/tune/qualification sont
reconnus sans refonte, sans promotion automatique du modèle. Compose monte
results/ en lecture seule dans les deux services pour recevoir les agrégats. Voir report/DEMO.md.

## Vérifier
```powershell
npm.cmd run api:generate
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
npm.cmd run start -- --port 3100 --hostname 127.0.0.1
```
Autre terminal dans frontend, backend toujours ouvert :
```powershell
npm.cmd run test:e2e
```
Playwright utilise Edge localement, Chromium en CI. Pour tester Docker, définir
CLAIMLENS_TEST_BASE_URL=http://127.0.0.1:3101 avant les tests. Pas de serveur autostart
afin de garder le contrôle sur les processus Windows. Les tests ajoutent des
versions aux dossiers synthétiques ; préférer une base isolée. Ils incluent les
quatre cas, SSE/polling, upload/Replay, What-if, correction/audit, erreurs,
géométrie RLE, agrégats/empreintes/CSV et responsive.
Les fixtures géométriques de test ne mesurent aucune performance d’un modèle.

Le bilan exact de cette livraison est dans report/verification.json.
La CI frontend réalise lint, types, build et navigateur contre un backend frais.

## Limites
Les modèles optionnels sont disabled dans l’environnement local de validation.
L’image Docker minimale ne contient pas les poids privés. Les annotations SVG
officielles ne sont pas des prédictions perceptives. SYN-002 reste en revue après
ajout du devis si la photo demeure inexploitable. Les scores sont non calibrés,
null reste non déterminé, zéro reste zéro. Le juge hors ligne ne décide pas.
Qualification indépendante YOLO11 en attente tant que ses agrégats définitifs
ne sont pas publiés. Aucune métrique V2 ne remplace l’historique 87e8ab0.
Le service est local, sans authentification. Les originaux et l’audit sont conservés.

## Design et actifs
AXA : bleu #00008F, rouge #FF1721, Source Sans 3 locale (OFL incluse).
Logo AXA original ; symbole ClaimLens distinct. La planche automobile est une
illustration interactive. Publico commerciale n’est pas incluse.
Références : https://brand.designsystem.axa.com/brand-identity-evolution-2025/
et https://www.axa.com/images/logo.png?version=4.21.21
