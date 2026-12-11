# Contrat API ClaimLens 1.0.0

API FastAPI locale sans authentification. Le snapshot machine lisible est `contracts/claimlens-openapi.json`. Génération depuis la racine avec `python -m backend.app.openapi`. Le frontend peut lancer `openapi-typescript ../contracts/claimlens-openapi.json -o lib/api-types.ts` depuis son dossier.

## Requêtes

| Méthode et chemin | Entrée | Succès |
| --- | --- | --- |
| GET `/api/health` | — | `Health`, les capacités indiquent la configuration et laissent les inférences au pipeline |
| GET `/api/claims/official-cases` | — | Liste des cas d’entrée synthétiques |
| GET `/api/claims` | `offset`, `limit`, `search`, `route` facultatifs | `ClaimPage` |
| POST `/api/claims` | `multipart/form-data`. Soit `case_id`, soit fichier JSON `declaration` et fichier(s) répété(s) `files` | `201 ClaimDetail` |
| GET `/api/claims/{id}` | — | `ClaimDetail` |
| POST `/api/claims/{id}/process` | JSON facultatif `{"bypass_cache": false}` | `202 RunAccepted` |
| GET `/api/claims/{id}/events` | `run_id` obligatoire, en-tête `Last-Event-ID` facultatif | Flux SSE |
| GET `/api/claims/{id}/runs/{run_id}` | — | `RunDetails` |
| GET `/api/claims/{id}/evidence` | `version` facultative | EvidenceStore conforme au JSON Schema officiel |
| GET `/api/claims/{id}/evidence/{eid}/source` | `version` facultative | `SourceView` avec texte sûr et/ou contenu binaire en base64 |
| GET `/api/claims/{id}/decision` | `version` facultative | `Decision` |
| GET `/api/claims/{id}/graph` | `version` facultative | Nœuds et relations typés |
| GET `/api/claims/{id}/extensions` | `version` facultative | `ExtensionReport`, observations, limites et états par module |
| POST `/api/claims/{id}/documents` | `multipart/form-data` avec `file` | `202 DocumentAdded` avec pièce immuable et nouveau run |
| GET `/api/claims/{id}/versions` | — | Frise, état de chaîne et hash de la tête |
| GET `/api/claims/{id}/versions/diff` | `from` et `to` | Changements de preuves, règles et décision |
| POST `/api/claims/{id}/whatif` | `base_version` et `operations`, liste discriminée par `operation` | `WhatIfResult` avec `what_if: true` |
| GET `/api/claims/{id}/letter` | `version` facultative | Projet de lettre rattaché à la version |
| GET `/api/claims/{id}/export` | — | Dossier et snapshots d’analyse |
| GET `/api/review/queue` | `route`, `offset`, `limit` facultatifs | Dossiers en revue humaine ou fraude |
| POST `/api/claims/{id}/review/corrections` | `expected_version` et `corrections` avec preuve, valeur, justification et source | `201 DecisionVersion` avec intervention |
| POST `/api/redteam/run` | — | Mesures de la suite de contrôles synthétiques locaux |
| GET `/api/redteam/results` | — | `RedTeamResults` |
| GET `/api/evaluation/results` | — | `EvaluationResults` |
| GET `/api/dashboard/summary` | — | Indicateurs réels de traitement et dossiers récents |

La déclaration multipart suit `ClaimInput`. Elle référence un identifiant de police du catalogue synthétique. Les entrées officielles sont copiées comme pièces immuables. Après création, `/process` démarre le premier run. L’ajout de document déclenche lui-même un run. Les types acceptés sont JSON pour la déclaration, TXT et PDF pour les devis, PNG/JPEG pour les images, et WAV, MP3, FLAC, OGG, WebM ou M4A pour l’audio. Les SVG sont réservés aux sources officielles contrôlées.

Sans `version`, les lectures utilisent la dernière version publiée du dossier. Une analyse en cours ou échouée laisse cette version disponible. Une mutation concurrente renvoie `409`. Les rubriques d’évaluation peuvent répondre `not_run` tant que les artefacts réels correspondants sont absents.

## SSE et erreurs

Le flux `text/event-stream` émet `stage`, `done` et `failed`. Chaque événement fournit un `id` séquentiel et un objet JSON `RunEvent`. `done` contient la version publiée. `failed` contient l’erreur structurée. Une reconnexion rejoue la fin du tampon. Le client peut interroger `/runs/{run_id}` toutes les deux secondes en cas d’interruption.

Toutes les erreurs applicatives utilisent `{"error":{"code":"…","message":"…","details":{}}}`. Les codes HTTP comprennent `404` pour une ressource absente, `409` pour un conflit, `413` pour une taille excessive, `422` pour une entrée invalide et `501` pour une capacité indisponible dans le squelette A0.

## Arbitrage et provenance

`coverage_decision`, `route` et `fraud_risk` sont trois champs. `risk.score` est une contribution observée entre 0 et 1. Une revue conserve une couverture `undetermined`. Les montants sont en EUR et `null` représente une valeur indéterminée. Les références `ev-…` pointent vers la version demandée. Les clauses sont identifiées par `C-…`.

Une preuve d’image distingue son type d’entrée, son extracteur et son modèle. Les boîtes s’expriment en pixels `[x1,y1,x2,y2]`. Les masques RLE alternent les longueurs de fond et de région, ligne par ligne. Les scores RAG indiquent leur méthode lorsqu’ils sont exposés. Un champ sans mesure reste nul. La lettre est un projet, la simulation est isolée, et la revue conserve les interventions dans l’historique.

`results/metrics.json` suit `BenchmarkResults` version `vericlaim-holdout-1`. `results/redteam.json` et `results/metamorphic.json` suivent respectivement `RedTeamResults` et `MetamorphicResults` version `1`. Les modèles, les secrets, les labels privés et les artefacts de contrôle indépendants restent hors de ces résultats.
