# Synchronisation frontend ClaimLens

Le serveur local expose l’API 1.0.0 à `http://127.0.0.1:8000` par défaut. Le [snapshot OpenAPI](contracts/claimlens-openapi.json) est la référence des types TypeScript. Le [contrat API](API_SPEC.md) décrit les routes.

## Les deux modes de lancement

- **Docker.** Exécuter `. .\scripts\Set-ClaimLensMultimodal.ps1`, puis `docker compose -f docker-compose.yml -f compose.multimodal.yml up --build -d`. `FRONTEND_PORT` et `BACKEND_PORT` conservent leurs rôles sur l’hôte. Le relais Next.js contacte `http://backend:8000`. Les deux montages `results` et le volume SQLite viennent du Compose de base.
- **Secours Windows.** Démarrer Uvicorn avec le profil multimodal local. Lancer le frontend avec `CLAIMLENS_BACKEND_URL=http://127.0.0.1:8000` et `CLAIMLENS_RESULTS_DIR` pointant sur `results/`. Le frontend continue de relayer les requêtes et le SSE. [Commandes complètes et transfert des poids](DEPLOIEMENT_MULTIMODAL.md)

## Configuration locale

| Variable | Valeur ou usage |
| --- | --- |
| `NEXT_PUBLIC_API_BASE_URL` | Vide avec le relais Next.js de même origine. Les routes incluent déjà le préfixe `/api`. |
| `CLAIMLENS_BACKEND_URL` | Adresse FastAPI vue depuis Next.js, `http://backend:8000` dans Compose et `http://127.0.0.1:8000` en local. |
| `CLAIMLENS_ALLOWED_ORIGINS` | Le backend accepte par défaut `http://localhost:3000` et `http://127.0.0.1:3000`. Pour une autre origine locale, définir une liste séparée par des virgules dans le processus Uvicorn. |
| `CLAIMLENS_STATE_DIR` | Répertoire SQLite du backend. Choisir un nouveau répertoire pour une démonstration isolée. Docker utilise son volume persistant. |
| `CLAIMLENS_REVIEW_ACTOR` | Identité locale utilisée dans les corrections enregistrées. Valeur par défaut `local-reviewer`. |
| `CLAIMLENS_VISION_*`, `CLAIMLENS_YOLO_WEIGHTS`, `CLAIMLENS_SAM_WEIGHTS`, `CLAIMLENS_WHISPER_MODEL`, `CLAIMLENS_TESSDATA`, `CLAIMLENS_BGE_*` | Configuration facultative du serveur. La clé éventuelle du VLM appartient uniquement au processus backend. Voir la [configuration des extensions](backend/claimlens/extensions/README.md). |

Depuis le dossier frontend, avec `openapi-typescript` installé dans les dépendances du projet.

```sh
npx --no-install openapi-typescript ../contracts/claimlens-openapi.json -o lib/api-types.ts
```

## Parcours à intégrer

| Étape | API et comportement |
| --- | --- |
| Santé et catalogue | `GET /api/health` distingue les capacités configurées et désactivées. `GET /api/claims/official-cases` liste les entrées synthétiques. |
| Import | Envoyer `POST /api/claims` en multipart avec `case_id`, ou avec un fichier JSON `declaration` et zéro ou plusieurs fichiers `files`. La réponse `201` crée le dossier puis le client demande une analyse. Avec `FormData`, le navigateur ajoute lui-même l’en-tête `Content-Type`. |
| Analyse | `POST /api/claims/{id}/process` renvoie `202` avec `run_id`. Le JSON facultatif `{"bypass_cache": true}` renouvelle l’analyse VLM. `POST /api/claims/{id}/documents` attend le champ multipart `file` et renvoie la nouvelle pièce avec un run déjà créé. |
| Décision et preuves | Lire `/decision`, `/evidence`, `/graph`, `/extensions` et `/letter` sous `/api/claims/{id}`. Transmettre `?version=` pour garder ces vues et `/evidence/{eid}/source` sur le même instantané. Une première décision indisponible renvoie `404` avec `version_not_found`. |
| Replay, simulation et revue | Lire l’historique avec `/versions` et les changements avec `/versions/diff?from=1&to=2`. Envoyer `base_version` à `/whatif` et `expected_version` à `/review/corrections`. Les analyses terminées et les corrections validées publient une version. Les simulations portent le marqueur `what_if: true`. La file de revue est `GET /api/review/queue`. |
| Indicateurs et évaluations | Lire `GET /api/dashboard/summary`, `GET /api/redteam/results` et `GET /api/evaluation/results`. `not_run` indique que l’artefact correspondant est absent. Une valeur `null` représente une mesure ou un montant indisponible. |

Les erreurs applicatives contiennent `error.code`, `error.message` et `error.details`. Un `409` peut signaler une opération déjà en cours ou une version devenue obsolète. Relire l’état du dossier avant de renouveler l’action. Afficher les extraits de `SourceView.text` comme du texte et n’utiliser `content_base64` qu’avec le type MIME fourni.

## Cycle de vie SSE

Ouvrir un `EventSource` sur `/api/claims/{id}/events?run_id={run_id}`. Écouter les événements nommés `stage`, `done` et `failed`. Chaque message fournit un identifiant séquentiel et un objet JSON `RunEvent`. Les messages de maintien de connexion sont des commentaires SSE.

- `stage` met à jour une étape. Dédupliquer par `run_id` et `sequence` et conserver les statuts `cached`, `unavailable`, `skipped` et `partial`.
- `done` donne la version réellement publiée. Fermer le flux et recharger les vues avec cette version.
- `failed` donne l’erreur structurée. Fermer le flux et garder la dernière décision publiée si elle existe.

Une reconnexion automatique peut rejouer les événements conservés depuis `Last-Event-ID`. Interroger `GET /api/claims/{id}/runs/{run_id}` en cas d’interruption prolongée et appliquer les mêmes états terminaux. L’état du run fait foi pour le repli par polling.

## Résultats d’évaluation et limites

- Les quatre parcours officiels reposent sur des documents synthétiques et les annotations des SVG officiels. Un résultat de vision ou de segmentation peut être absent. Le frontend affiche le statut du module et ses limites.
- `GET /api/evaluation/results` sert les agrégats des 200 dossiers réservés sur le moteur gelé `87e8ab0`. Les erreurs exposent un champ `count` par catégorie, et les matrices utilisent les lignes pour la référence et les colonnes pour la prédiction. Étiqueter le corpus comme synthétique et l’inférence comme réellement exécutée.
- L’ablation RAG, la validation réelle sur photos VehiDE et les mesures VLM se trouvent dans les sorties distinctes de `results/`. La [note expérimentale](EVALUATION_FINALE.md) décrit les modèles exécutés, les limites et les données à utiliser pour les graphiques.
- Le [rapport vision GPU](VISION_GPU.md) détaille les nouvelles mesures sur le réglage VehiDE. En configuration candidate, `extractor` distingue `yolo11-seg` et `yolo-world`. Les boîtes pixel et les masques RLE restent servis par `/extensions` via les mêmes champs. Superposer les coordonnées sur l’image avec orientation EXIF appliquée. Afficher les observations visuelles comme des indices non calibrés.
- Le [pilote Colab](results/vehide-colab-pilot.json) est un résultat de réglage. Le [contrôle API final](results/yolo11-final-fastapi.json) atteste trois boîtes, trois masques et une revue humaine avec le poids retenu à 0,20. Le mode VLM guidé reste désactivé par défaut après les délais dépassés lors du contrôle. La structure de `/extensions` et les événements SSE restent compatibles.
- La [qualification finale sur photos](VISION_GPU.md#qualification-finale) est un résultat scientifique distinct de `/api/evaluation/results`, qui continue de servir les 200 dossiers réservés du moteur gelé. Les courbes, scores par classe et latences YOLO se lisent dans les artefacts versionnés de `results/`. L’interface peut montrer les boîtes et masques délivrés par `/extensions` avec le statut de l’étape `yolo11_seg` et la provenance de la preuve.
- Les [comparaisons audio, vision contextuelle et juge](AUDIO_VISION_JUGE.md) fournissent des agrégats JSON et CSV séparés pour l’Evaluation Lab. Les déclarations audio sont synthétiques. Les essais visuels utilisent le réglage VehiDE et un témoin synthétique identifié. Le juge évalue des dossiers synthétiques hors ligne et ne participe pas à l’arbitrage. Une décision dont les citations échouent à la vérification retourne le code applicatif `invalid_published_citations` dans l’enveloppe d’erreur habituelle.
- Une décision de revue fraude signale un contrôle nécessaire. Afficher séparément couverture, routage et score de risque.
- Le service est local et sans authentification. L’URL côté navigateur doit pointer vers le port hôte. Le [rapport de développement](results/claimlens-official-development.json) et le [contrôle des extensions](results/vericlaim-extension-smoke.json) couvrent des périmètres distincts.
