# ClaimLens — Validation expérimentale et intégration Evaluation Lab

## Jeu réservé et moteur gelé

L’inférence des 200 dossiers synthétiques a utilisé le moteur publié `87e8ab0fec063279cceecce4ef9ab613a3c9a7ad`. Elle a reçu uniquement les entrées. Un processus distinct a vérifié les empreintes des prédictions et de la configuration avant de lire les labels et d’écrire les agrégats. Le manifeste privé, les entrées, les labels, les transcriptions et les prédictions individuelles restent dans le coffre local. Les règles, seuils, prompts et paramètres du run figurent dans [le protocole gelé](results/holdout-protocol.json).

Le SHA-256 de l’adaptateur correspond au fichier `backend/evaluation/run_frozen_holdout.py` du commit `0aaf58f`. Cet adaptateur refuse d’exécuter un checkout dont le moteur diffère du commit gelé. Les empreintes du protocole portent sur les fichiers tels que lus au moment de l’exécution, avec leurs fins de ligne locales.

| Mesure | Résultat |
| --- | ---: |
| Dossiers traités | 200/200 |
| Exactitude de la couverture | 150/200 |
| Exactitude du routage | 150/200 |
| Exactitude du niveau de risque fraude | 150/200 |
| Décisions exactes selon les champs annotés | 150/200 |
| Revue humaine / fraude | 100/200 / 50/200 |
| Fraude binaire, précision / rappel / F1 | 1,00 / 1,00 / 1,00 |
| Latence moteur CPU, moyenne / médiane / P95 | 1,18 s / 1,37 s / 3,65 s |

Les 50 erreurs de couverture correspondent à des cas attendus couverts qui sont restés indéterminés et ont été envoyés en revue humaine. Le test n’a relevé aucune automatisation indue parmi les cas attendus en revue, aucun paiement accordé à un cas exclu, aucun refus d’un cas couvert et aucun dossier suspect traité automatiquement. Les métriques binaires utilisent le niveau `high` comme signal positif, avec 50 vrais positifs, 150 vrais négatifs et zéro faux positif ou négatif sur ce jeu synthétique équilibré. Ces résultats ne permettent pas d’estimer les taux en production.

| Modalité | Exécution | Mesure |
| --- | ---: | --- |
| Formulaire | 200/200 | 400/400 champs corrects |
| Devis TXT | 50/50 | 100/100 champs corrects |
| PDF scanné, Tesseract français et anglais | 50/50 | 100/100 champs corrects |
| Contrat, BM25 exhaustif | 200/200 | 150/200 jeux de clauses minimales retrouvés |
| Audio synthétique, Whisper tiny CPU int8 | 100/100 | WER 15,45 % et 143/275 faits corrects |
| SVG réservé | 0/150 | Aucune estimation de performance perceptive |

Pour l’audio, 75 erreurs concernent la zone de dommage, 45 le montant et 12 la date. Le premier passage Whisper a duré 6,88 s, avec chargement du modèle inclus. Les 99 passages suivants ont duré 2,00 s en moyenne. Les latences du holdout incluent la préparation de chaque dossier et l’analyse, avec temps d’initialisation du pipeline mesuré séparément. Aucun appel facturable externe n’était configuré. Le coût CPU et électrique reste inconnu.

## Vision sur VehiDE v1

Les métadonnées de l’éditeur Kaggle indiquent Apache 2.0. L’archive publique a été téléchargée anonymement. Sa partition de validation contient 2 324 images et couvre les fichiers du manifeste `0Val_via_annos.json`. Le script classe les noms par SHA-256 de `claimlens-vehide-v1:<nom>`, puis sélectionne les 16 premiers. Les polygones ont été rasterisés pour les masques de référence et leur rectangle englobant a servi de référence pour les boîtes. L’appariement un-à-un utilise un seuil IoU de 0,5, la confiance décroissante et aucune équivalence de catégories. Le seuil YOLO est 0,25 et la fusion limite le nombre de régions à huit par photo. [VehiDE sur Kaggle](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection)

| Variante | Cas exécutés | TP / FP / FN | Précision / rappel / AP50 |
| --- | ---: | ---: | ---: |
| YOLO-World, boîtes | 16/16 | 0 / 2 / 32 | 0 / 0 / 0 |
| YOLO-World + SAM, masques sur boîtes prédites | 2/16 | 0 / 2 / 32 | 0 / 0 / 0 |

SAM a produit deux masques associés aux deux détections de YOLO. Les régions n’atteignent pas le seuil de localisation. Sur les photos 2 et 14, YOLO a signalé une déformation avec des scores de 0,499 et 0,591 et a manqué les régions de référence. La photo 1 contient une région annotée et aucune détection. Aucun vrai positif n’a été observé dans cet échantillon. Le premier passage YOLO a duré 23,27 s et les 15 suivants 1,38 s en moyenne. Les deux passages SAM ont pris 25,83 s et 21,86 s. Le benchmark avait d’autres expériences CPU concurrentes. Ces temps décrivent cette exécution et les P95 vision reposent sur de petits effectifs.

Les poids, boîtes, confiances, masques et annotations par document sont gardés dans le répertoire temporaire local. Les [résultats publics VehiDE](results/vehide-validation.json) utilisent des numéros d’échantillon sans nom de fichier. Les [résultats SVG du test d’intégration](results/vericlaim-extension-smoke.json) restent un ensemble distinct. Le test SAM sur boîte fournie dans ce fichier est un contrôle du segmenteur à partir d’une région connue.

Sous Windows, le téléchargement complet et le banc visuel peuvent être reproduits depuis la racine du dépôt, avec les [dépendances optionnelles](backend/claimlens/extensions/README.md) et des poids locaux déjà configurés.

```powershell
$archive = Join-Path $env:TEMP 'ClaimLens-vehide-v1.zip'
$private = Join-Path $env:TEMP 'ClaimLens-vehide-reproduction'
$slug = 'hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection'
curl.exe --fail --location --output $archive "https://www.kaggle.com/api/v1/datasets/download/${slug}?datasetVersionNumber=1"
New-Item -ItemType Directory -Force (Join-Path $private 'report')
python -m backend.evaluation.run_vehide --archive $archive --weights $env:CLAIMLENS_TEST_VISION_WEIGHTS --private $private --output (Join-Path $private 'report') --count 16
```

L’archive est lue directement. Les cas de validation se trouvent sous `validation/validation/` dans la version 1. Le répertoire `image/` contient la partition d’entraînement.

## VLM local et fusion

L’adaptateur existant s’appuie sur un endpoint multimodal OpenAI-compatible. Pour une instance locale, définir `CLAIMLENS_VISION_URL=http://127.0.0.1:51783/v1/chat/completions` et `CLAIMLENS_VISION_MODEL` au nom annoncé par le serveur avant de démarrer Uvicorn. `CLAIMLENS_VISION_API_KEY` est facultative pour un fournisseur local. Les trois photographies de cette comparaison sont les trois premières du sous-ensemble VehiDE. La gravité ne dispose pas de référence dans ce test. Les observations acceptées passent le schéma `VisualReading` puis les validations de preuves existantes. Les comparaisons reposent sur l’image entière puisque le VLM configuré ne renvoie pas de boîte.

SmolVLM2-500M Q8 a été installé en local sur llama.cpp b8500. Son gabarit intégré a provoqué trois erreurs HTTP 400 en supprimant le marqueur image. Le [gabarit expérimental](backend/evaluation/smolvlm-media.jinja) préserve ce marqueur et a permis six réponses HTTP 200 sur trois photos, avec deux tentatives par photo. Les trois résultats ont échoué à la validation JSON. Les temps cumulés de ces appels ont été de 13,18 s, 16,06 s et 13,21 s. [SmolVLM2 Q8, Apache 2.0](https://huggingface.co/ggml-org/SmolVLM2-500M-Video-Instruct-GGUF) · [Documentation multimodale llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md)

Avec le schéma JSON imposé par llama.cpp dans le banc expérimental, une réponse sur trois a franchi le validateur de structure. La vérification manuelle a écarté cette réponse, qui transcrivait un identifiant de véhicule avec une confiance à zéro. Les deux autres réponses ont échoué au contrôle de structure. Aucune preuve de dommage VLM exploitable ni association VLM–YOLO n’a été retenue pour SmolVLM2. Les 37,56 s en moyenne par photo incluent les nouvelles tentatives. [Résultats VLM et fusion](results/vlm-fusion.json)

Un premier essai Qwen3-VL-2B Instruct Q4 à résolution native a dépassé le délai de 90 s sur la première photo. L’encodage image seul a pris 86,7 s pour 1 200 tokens image. Avec le même prompt, un plafond de 384 tokens image et une sortie JSON contrainte dans le banc, Qwen a rendu trois réponses conformes au schéma en 36,53 s en moyenne. Les trois transcrivaient des marquages ou du texte incrusté sans décrire les dommages. La revue les a écartées. Les sorties valides en structure n’ont fourni aucune nouvelle preuve de dommage, aucune localisation corroborée et aucune validation de la gravité. [Résultats Qwen et fusion](results/qwen-vlm-fusion.json) · [Poids Qwen3-VL, Apache 2.0](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF) · [llama.cpp b8500, MIT](https://github.com/ggml-org/llama.cpp/tree/b8500)

## Ablation du retrieval contractuel

Les trois méthodes ont reçu les mêmes 20 requêtes publiques écrites à la main, sur les cinq clauses du même contrat synthétique. Les requêtes sont réparties à parts égales entre le français et l’anglais. La référence désigne une clause pertinente par requête. L’encodeur est BGE-large-en-v1.5 et le réordonnanceur est BGE-reranker-v2-m3. [Encodeur BGE, MIT](https://huggingface.co/BAAI/bge-large-en-v1.5) · [Réordonnanceur BGE, Apache 2.0](https://huggingface.co/BAAI/bge-reranker-v2-m3)

| Variante | P@1 | R@3 | MRR | Médiane par requête |
| --- | ---: | ---: | ---: | ---: |
| BM25 exhaustif | 25 % | 80 % | 0,537 | 0,19 ms |
| BGE dense | 50 % | 90 % | 0,717 | 298 ms |
| Hybride avec réordonnancement | 90 % | 100 % | 0,950 | 3 204 ms |

Le premier encodage des clauses, avec chargement de l’encodeur, a pris 44,21 s. Les requêtes suivantes ont réutilisé les vecteurs de passage. Le premier appel hybride inclut le chargement du réordonnanceur. Le backend continue d’appliquer ses règles déterministes aux conclusions. Ces métriques mesurent le classement de clauses sur un contrat et 20 requêtes. Elles ne mesurent pas la qualité de décision sur les 200 dossiers réservés. Les requêtes publiques classées en erreur figurent dans [les résultats de l’ablation](results/contract-ablation.json).

## Optimisation BM25

Le calcul des fréquences inverses et de la normalisation des longueurs est mis en cache à l’initialisation de l’index. La formule, l’ordre des opérations et le classement conservent leur comportement. Les scores et classements correspondent exactement à la révision de référence sur 120 requêtes pour chacun des deux catalogues de cinq et 50 clauses. Le microbenchmark a mesuré respectivement 131,3 à 107,7 µs et 796,4 à 606,0 µs par calcul BM25. Le moteur du holdout reste identifié par son commit d’origine. [Microbenchmark BM25](results/bm25-optimization.json)

Les 48 tests passent avec l’OCR, Whisper, la vision et BGE activés pour les tests d’intégration. Les quatre décisions officielles correspondent aux références. Le snapshot régénéré a le SHA-256 canonique `d12fd1a7917b3fd75c9cda02e2be9f8c43d528db74456736864168113bb8bf1b`. Le build Docker et la lecture de l’agrégat embarqué ont été vérifiés. Le profil Ruff `E4,E7,E9,F,I` et le formatage passent. Le profil étendu présente les mêmes 25 alertes qu’à `87e8ab0`.

## Intégration frontend et rapport

- `GET /api/evaluation/results` lit l’artefact du benchmark terminé. Il retourne `status: completed` et un objet `metrics` de version `vericlaim-holdout-1`. Utiliser `evaluation_cases` comme dénominateur, `groups[].mode: real` et `cached: false` comme provenance de l’inférence originale. Les dossiers sont synthétiques et le pipeline a exécuté l’inférence réelle. Les matrices utilisent la convention référence → observé → effectif.
- Les listes d’erreurs sont agrégées par attribut ou statut. Lire `count` et afficher `null` ou `untested_modalities` comme absence de mesure. Pour le SVG, zéro champ correct représente un défaut de couverture de l’extracteur dans ce benchmark.
- Ajouter les sorties VehiDE et l’ablation au rapport ou à l’Evaluation Lab à partir des fichiers JSON/CSV de `results/`. L’endpoint d’évaluation existant sert l’agrégat du holdout. Les graphiques vision et RAG utilisent leurs propres effectifs.
- Les routes, les champs JSON publics, les événements SSE `stage`, `done`, `failed` et le snapshot OpenAPI conservent leur contrat. [Contrat API](API_SPEC.md)
- Le démarrage Docker depuis la racine utilise `docker compose up --build backend` et sert l’agrégat du holdout à `http://127.0.0.1:8000/api/evaluation/results`. Le [démarrage Python](README.md) reste disponible.

Les expériences locales utilisent un Intel i7-10610U à quatre cœurs et huit threads, 31,2 Gio de RAM, un GPU Intel UHD sans CUDA et environ 193 Gio libres avant téléchargement. Les modèles restent optionnels. Le paquet Ultralytics utilise l’AGPL-3.0 ou une licence entreprise selon l’usage. Le dépôt amont SAM utilise Apache 2.0. [Licence Ultralytics](https://www.ultralytics.com/license) · [Licence SAM](https://github.com/facebookresearch/segment-anything/blob/main/LICENSE)
