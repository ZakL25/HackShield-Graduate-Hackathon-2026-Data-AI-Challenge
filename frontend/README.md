# ClaimLens — frontend (B1)

Application Next.js App Router / TypeScript, réservée au périmètre B.
Le backend, la logique métier, le contrat OpenAPI, Compose et la CI restent sous la responsabilité de A.

## Lancement local (PowerShell)

Depuis la racine du dépôt :

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Ouvrir l’URL imprimée par Next.js, généralement http://localhost:3000.
Source Sans 3 est hébergée localement (licence OFL incluse). Aucun téléchargement de police au build ni requête Google Fonts.

## État réel de B1

- Layout français, navigation active, menu mobile, thèmes sombre/clair persistants.
- Routes : /, /claims, /claims/[id], /review, /redteam, /evaluation.
- Espace dossier : analyse, décision, preuves/médias, contrats, graphe, pièces demandées, Replay, simulation et projet de courrier.
- États chargement/erreur/indisponible, navigation clavier des onglets et lien d’évitement.
- Providers TanStack Query et next-themes ; primitives UI et base de composants compatible shadcn.
- Transport API avec erreurs HTTP structurées, timeout et support FormData ; il ne définit aucun contrat métier.
- Les vues ne sont PAS connectées à l’API. Elles n’annoncent ni résultat, ni succès de modèle, ni métrique inventée.
- Les composants YOLO/SAM, OCR, transcription, Hybrid RAG, correction humaine et courrier restent à implémenter après réception des contrats.

## Configuration API (à fournir par A)

Copier .env.example vers .env.local si nécessaire, puis redémarrer Next.js.
NEXT_PUBLIC_API_BASE_URL doit être accessible au NAVIGATEUR (ex. http://localhost:8000), jamais http://backend:8000.
Ne mettre aucun secret dans les variables NEXT_PUBLIC_*.
NEXT_PUBLIC_USE_FIXTURES=false par défaut. Si true, une bannière apparaît ; aucune fixture n’est encore chargée.
Les fixtures attendent le snapshot partagé et ne servent jamais de repli silencieux.

## Types OpenAPI

A fournit API_SPEC.md et contracts/claimlens-openapi.json depuis la branche commune.
Depuis frontend :

```powershell
npm.cmd run api:generate
```

La génération échoue explicitement si le snapshot est absent ; aucun api-types.ts fictif n’est créé.

## Vérifications

```powershell
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run build
npm.cmd run test:e2e
```

Les tests Playwright utilisent Microsoft Edge installé, le port 3100 et un build de production préalablement généré.
Démarrer au préalable le serveur sur ce port dans un terminal séparé (commande ci-dessous). Les captures et traces restent dans test-results/ (ignoré par Git).
Sur une machine sans Edge, adapter le channel Playwright à un navigateur installé.
Ces tests portent sur le shell UI ; ils ne prouvent pas un parcours métier réel.

## Docker : transmission à A

Le contexte de build du Dockerfile est frontend/.
NEXT_PUBLIC_API_BASE_URL est un ARG de build : le définir au build avec une URL accessible depuis le navigateur.
Le conteneur écoute sur 3000 et s’exécute avec l’utilisateur node.
Compose, exposition locale et CORS sont configurés par A. Docker n’est pas validé par les tests de build Next.js.

## Intégration suivante

1. Récupérer le commit de fondation de A et générer les types.
2. Brancher les dossiers, l’import, la décision et les sources avec leurs états 404/409/422/501.
3. Brancher les runs/SSE et le polling par run, sans recharger une ancienne décision comme résultat du nouveau run.
4. Ajouter pièce, Replay et simulation isolée.
5. Intégrer progressivement les extensions multimodales et les résultats d’évaluation réels.

Contrats à préciser avec A : coordonnées/dimensions originales des images et masques ; pages/coordonnées OCR ;
segments audio ; scores de recherche distincts de l’applicabilité ; interventions humaines versionnées ;
formats de courrier ; événements et capacités indisponibles.

### Serveur pour les tests navigateur sous Windows
Avant npm run test:e2e, démarrer dans un autre terminal :
npm.cmd run start -- --port 3100 --hostname 127.0.0.1
Garder ce serveur ouvert pendant les tests, puis le fermer avec Ctrl+C.
Le runner ne gère pas le serveur afin de permettre un arrêt explicite sous Windows.

## Direction visuelle — Bureau d’expertise

La navigation principale est horizontale ; le dossier utilise un index latéral numéroté.
L’accueil est un registre de travail, sans cartes de métriques ni résultats décoratifs.
Thème AXA bleu/blanc/rouge, Source Sans 3 locale et thème sombre assorti. Titres et corps utilisent Source Sans 3 ; Publico Headline n’est pas fourni.
Le thème clair est proposé par défaut ; un choix de thème déjà enregistré reste conservé.
La planche automobile dessus/profil est une illustration SVG interactive explicitement étiquetée, pas une analyse.
Les codes de couverture, risque, cache et simulation restent distincts.

## Références AXA et actifs

- Identité officielle 2025 : https://brand.designsystem.axa.com/brand-identity-evolution-2025/
- Logo AXA original : https://www.axa.com/images/logo.png?version=4.21.21 (public/brand/axa-logo.png), conservé sans modification.
- Source Sans 3 : https://github.com/adobe-fonts/source-sans ; fichier WOFF2 depuis la branche release et licence OFL dans public/fonts/.
- Publico Headline est une police commerciale non incluse. Les titres utilisent Source Sans 3 Bold ; une intégration Publico exige les fichiers sous licence fournis par l’équipe.
- Le symbole ClaimLens et son favicon sont des créations graphiques distinctes ; le logo AXA identifie le contexte du hackathon. Le prototype reste une réalisation de l’équipe Overfitting Club.
- La planche de véhicule est un SVG interactif interne, pas une capture bitmap ni une détection réelle.
