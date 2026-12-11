# Extensions VeriClaim pour ClaimLens

Les extensions s’utilisent depuis le backend en plus du parcours automobile existant. Les spécialistes reçoivent des pièces déjà contrôlées. Les seules valeurs destinées à l’arbitre sont les observations validées de l’EvidenceStore. Les statuts d’exécution, la lettre et les interventions restent des objets associés à la version publiée.

## Démarrer

Les profils de dépendances sont indépendants. Installer uniquement les profils à activer dans un environnement isolé. Conserver les versions Python et PyTorch compatibles avec le backend et la machine d’exécution.

```powershell
python -m pip install -r backend/claimlens/extensions/requirements-ocr.txt
python -m pip install -r backend/claimlens/extensions/requirements-audio.txt
python -m pip install -r backend/claimlens/extensions/requirements-vision.txt
python -m pip install -r backend/claimlens/extensions/requirements-rag.txt
python -m pytest -q -p no:cacheprovider
```

| Composant | Entrée locale | Comportement |
| --- | --- | --- |
| Vision | `UltralyticsDetector(weights, device)`, `UltralyticsSam(weights, device)` et adaptateur du VLM déjà approuvé | Conserver les observations VLM si le détecteur ou SAM est indisponible. Distinguer une inférence exécutée sans détection d’un modèle indisponible. |
| RAG | `LocalBge(encoder_dir, reranker_dir, device)` | BM25, fusion des rangs RRF puis BGE reranker. Sur le contrat court, l’indisponibilité de l’encodage laisse toutes les clauses consultables dans l’ordre BM25. |
| Audio | `LocalWhisper(model, device, compute_type)` et valeurs normalisées sourcées des autres pièces | Décodage borné, transcription, horodatage et faits candidats en français. Une absence d’audio est signalée comme facultative. Une contradiction audio appelle une vérification. |
| OCR | `Tesseract(tessdata, languages)` et pages PDF contrôlées | Lire le texte natif page par page, lancer l’OCR sur une page sans texte, conserver la page source et signaler chaque erreur de qualité séparément. |
| Lettre | `draft_letter` reçoit un objet construit depuis une décision publiée et ses motifs validés | Projet en français lié à la version. Inclut les clauses vérifiées, le montant et la franchise lorsqu’ils sont déterminés, ainsi que les pièces demandées. |
| Revue | `ReviewService` reçoit l’adaptateur de stockage versionné, le recalcul pur et les champs modifiables | Vérifie le rattachement des justificatifs, conserve la version remplacée via le dépôt et publie atomiquement la nouvelle version et l’intervention. |

Les arguments des modèles sont des chemins de configuration opérateur. Provisionner les poids localement depuis des révisions identifiées. Pour YOLO-World, installer également OpenAI CLIP depuis son dépôt officiel et déposer `ViT-B-32.pt` dans `weights_dir/clip` de la configuration Ultralytics. Consigner les révisions et les empreintes SHA-256 de YOLO, SAM et CLIP. Déployer un worker sans accès réseau pour l’inférence. Les distributions de poids et de données de langue sont indépendantes de ces fichiers. [YOLO-World](https://docs.ultralytics.com/models/yolo-world) · [SAM](https://docs.ultralytics.com/models/sam) · [OpenAI CLIP](https://github.com/openai/CLIP)

Les tests d’inférence sont opt-in.

- `CLAIMLENS_TEST_TESSDATA` désigne les données Tesseract `fra+eng`.
- `CLAIMLENS_TEST_WHISPER_MODEL` désigne le répertoire du modèle local. `CLAIMLENS_TEST_WHISPER_WAV` désigne un WAV synthétique français contenant le mot « sinistre ».
- `CLAIMLENS_TEST_VISION_WEIGHTS` désigne le répertoire avec `yolov8s-worldv2.pt`, `sam_b.pt` et `clip/ViT-B-32.pt`. `CLAIMLENS_TEST_VISION_PNG` désigne le PNG rasterisé à partir de l’illustration officielle `damage-front-bumper.svg`.
- `CLAIMLENS_TEST_BGE_DIR` désigne le répertoire contenant les deux snapshots locaux avec les noms `bge-large-en-v1.5` et `bge-reranker-v2-m3`.

Les tests de comportement injectent des observations contrôlées. Les mesures d’inférence proviennent des tests opt-in et des contrôles locaux qui chargent les poids et exécutent la prédiction.

## Frontière d’intégration

- Créer un `Source` à partir de l’identifiant logique et du SHA-256 de la pièce immuable. Résoudre `document:<id>#<localisateur>` dans le magasin d’A après vérification de l’appartenance du document au dossier. La version de décision détermine l’ensemble des pièces admissibles.
- Réserver le traitement SVG au convertisseur autorisé et fournir à la fusion le SHA-256 validé du SVG source et son PNG dérivé. Les boîtes sont exprimées en pixels `[x1,y1,x2,y2]` du raster analysé. Les masques RLE alternent fond et région en ordre lignes, avec la taille du raster. Le score est hérité de la détection quand SAM fournit le contour. Les associations VLM–YOLO demandent la même catégorie et un IoU d’au moins 0,5. Les observations sans boîte restent au niveau de l’image.
- Vérifier les formats, vitesses, tailles et dimensions dans le worker d’ingestion, puis publier les statuts `completed`, `partial`, `unavailable`, `skipped` ou `failed` avec la durée mesurée. Les erreurs OCR ne fournissent aucun texte exploitable. Les faits audio restent des candidats documentés tant que leur transcription et leur pertinence ne sont pas vérifiées.
- Les scores de détection, de vision et d’OCR sont des indices non calibrés. Les observations auxiliaires ne déclenchent pas de couverture ou de revue fraude de leur propre initiative. Le VLM et les poids spécialisés complètent les sources disponibles. Le moteur conserve ses règles de décision actuelles.
- Construire l’index sur une révision de contrat. Les recherches produisent des candidats, puis `validate_citations` vérifie l’identifiant, le texte exact et le lien entre l’extrait et le finding approuvé par les règles. Les passages approuvés viennent d’un mapping clause/règle révisé, jamais d’un score de similarité. BGE dense est anglophone. Mesurer les requêtes françaises dans un groupe distinct.
- Fournir `ReviewRepository.compare_and_publish_review` à partir des transactions/verrous du magasin officiel. Recalculer la cohérence, le risque, les blocages et les citations avant publication. Publier la correction, la preuve révisée, la décision et l’événement historique dans la même opération. La revue n’a pas de base de versions autonome.
- Générer la lettre depuis les motifs publiés et les citations approuvées de la version même. L’identité de l’assuré et la transmission du projet restent en dehors de l’adaptateur.

## API proposée à A et au frontend

Ces extensions demandent un accord de versionnement avec A. La référence locale utilisée ici précède A0. Les routes et champs ci-dessous restent des propositions pour le futur contrat partagé.

| Proposition | Contrat et comportements |
| --- | --- |
| Étendre l’ajout de documents existant | Autoriser l’audio facultatif après validation MIME/décodage. Retourner l’identifiant immuable de la pièce selon le contrat existant. Les PDF scannés passent par le traitement PDF existant. |
| Étendre le détail versionné des sources | Dans les attributs de preuve, exposer numéros de page, intervalle audio, fournisseur, limites, grille de pixels, boîtes et références des masques. Pour les gros masques, servir une ressource de lecture dédiée contrôlée par le dossier et la version. La transcription et l’extrait restent du texte. |
| Étendre SSE et polling par run | Rapporter les états des étapes YOLO, SAM, VLM, OCR, Whisper et recherche contractuelle, avec modèle, durée et cache lorsque mesurés. La publication de décision continue à suivre la validation et le cycle de vie du run d’A0. |
| `GET /api/claims/{id}/letter?version=` | Projet plain-text avec `claim_id`, `decision_version`, `subject`, `text`, `evidence_ids` et `clause_ids`. Si aucune décision durable ou si ses références sont invalides, renvoyer une erreur structurée. |
| `GET /api/review/queue?route=&cursor=` | Afficher une ligne par version courante en revue, avec identifiant, routage et date de publication. Trier par file puis ancienneté. Le magasin applique la pagination et les droits. |
| `POST /api/claims/{id}/review/corrections` | Recevoir la version attendue, une preuve, un champ autorisé, la valeur, le motif et la référence du justificatif. Déterminer l’acteur côté serveur. Renvoyer la nouvelle version validée, `409` en cas de concurrence, `422` si la correction est invalide. |
| Étendre Replay et Évaluation | Exposer les interventions validées avec liens avant/après. Adopter un schéma versionné pour les mesures avancées après accord. L’API publique d’évaluation reçoit les mesures, indépendamment des entrées et labels réservés. |

## Évaluation

Le contrôle local publie ses mesures par module, avec un seul exemple par modalité. Les résultats du pipeline, des cas officiels et du jeu réservé nécessitent une exécution distincte. [Résultats du contrôle local](../../../results/vericlaim-extension-smoke.json)

`backend/evaluation/vericlaim_holdout.py` prépare 200 dossiers équilibrés, avec entrées, pièces et annotations distinctes. Les cas incluent des déclarations, des devis textuels ou scannés et des illustrations SVG générées. Une voix française eSpeak NG hors ligne est facultative. Aucune photo réelle ne fait partie du générateur. Les scénarios et leurs sorties de référence sont définis dans le banc d’évaluation, indépendamment du moteur.

Après gel des règles, la personne responsable du test crée le jeu avec une graine aléatoire privée et un dossier hors du dépôt. Sous Windows, utiliser un parent dont les ACL permettent uniquement à cette personne de lire les labels et la graine, puis copier exclusivement `inputs/` vers un processus d’inférence séparé. Publier le nombre de dossiers, l’empreinte d’engagement de la graine et les résultats agrégés. Garder les labels et la graine dans le dossier réservé jusqu’à la fin de l’évaluation.

```text
python -m backend.evaluation.vericlaim_holdout --output <jeu-prive> --custodian-seed-file <coffre-prive> [--espeak-ng <binaire-local>]
python -m backend.evaluation.vericlaim_metrics --labels <labels.jsonl> --predictions <predictions.jsonl> --output <metrics-holdout.json>
python -m backend.evaluation.vericlaim_metrics --official-labels data/synthetic-dataset/expected-results.json --predictions <predictions-officielles.jsonl> --output <metrics-officielles.json>
```

L’adaptateur d’inférence écrit une ligne JSON par dossier avec `case_id`, `status`, `mode` (`real` ou `controlled`), `cached`, la décision effective et les modalités observées. Les champs `elapsed_ms` et `cost_eur` restent absents ou nuls si la mesure manque. Utiliser le même format par modalité dans `modalities`, avec `fields` pour les valeurs extraites, le texte transcrit et les régions annotées. La mesure d’overlap compare les boîtes et masques dans la même grille de référence. Fixer le périmètre des mesures, la révision des poids et le hash des règles avant le premier run. Les photos autorisées et les SVG se publient dans deux catégories. Les tests structuraux du générateur ne sont pas des résultats du jeu réservé.

## Licences

| Composant | Licence publiée |
| --- | --- |
| Ultralytics et checkpoints YOLO-World | AGPL-3.0 ou licence Enterprise dans les conditions de l’éditeur. L’activation dans un déploiement AXA dépend du régime de distribution retenu. [Licence Ultralytics](https://www.ultralytics.com/license) |
| SAM de Meta | Apache-2.0 pour le modèle d’origine. L’adaptateur utilisé ici passe par la bibliothèque Ultralytics. [Licence du modèle Meta](https://github.com/facebookresearch/segment-anything/blob/main/LICENSE) |
| OpenAI CLIP | MIT pour le dépôt officiel. [Licence CLIP](https://github.com/openai/CLIP/blob/main/LICENSE) |
| BGE dense et reranker | MIT pour l’encodeur, Apache-2.0 pour le reranker. [Fiche de l’encodeur](https://huggingface.co/BAAI/bge-large-en-v1.5) · [Fiche du reranker](https://huggingface.co/BAAI/bge-reranker-v2-m3) |
| Whisper et Faster Whisper | MIT pour Whisper et ses poids ainsi que Faster Whisper. Les licences de CTranslate2, PyAV et du binaire FFmpeg dépendent de la distribution installée. [OpenAI Whisper](https://github.com/openai/whisper#license) · [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) · [Poids Systran](https://huggingface.co/Systran/faster-whisper-tiny) |
| OCR | pypdf BSD-3-Clause, pypdfium2 Apache-2.0 ou BSD-3-Clause, PDFium de type BSD, Tesseract et ses données de langue Apache-2.0. Les roues PDFium et tesserocr distribuent des licences de dépendances natives. [pypdf](https://github.com/py-pdf/pypdf) · [PDFium](https://github.com/pypdfium2-team/pypdfium2#licensing) · [Tesseract](https://github.com/tesseract-ocr/tesseract) · [Données de langue](https://github.com/tesseract-ocr/tessdata_fast) |
| Dépendances et audio synthétique | Sentence Transformers Apache-2.0, PyTorch BSD-3-Clause, Pillow HPND, tesserocr MIT et eSpeak NG GPL-3.0. Vérifier les notices des versions distribuées. [Sentence Transformers](https://github.com/huggingface/sentence-transformers) · [PyTorch](https://github.com/pytorch/pytorch) · [Pillow](https://github.com/python-pillow/Pillow) · [tesserocr](https://github.com/sirfz/tesserocr) · [eSpeak NG](https://github.com/espeak-ng/espeak-ng) |
