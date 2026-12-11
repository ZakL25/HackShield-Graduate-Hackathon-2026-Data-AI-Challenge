# ClaimLens — YOLO11-seg et qualification visuelle

Le pilote spécialisé est exécutable sur Kaggle et Google Colab. Les mesures locales ci-dessous concernent YOLO-World et ColCar ONNX. La qualification du nouveau checkpoint nécessite les poids entraînés, des prédictions sur le test indépendant et un parcours FastAPI avec ce même modèle.

## Variante Google Colab

Importer [le notebook autonome Colab](notebooks/claimlens_vehide_colab.ipynb) dans [Google Colab](https://colab.research.google.com/). Choisir **Exécution → Modifier le type d’exécution → GPU T4**, puis **Exécution → Tout exécuter**. La première cellule vérifie CUDA. Le téléchargement public de VehiDE v1 et la préparation reprennent les empreintes du pilote Kaggle. Les 470 images du test sont exclues de la vue utilisée pour l’entraînement.

La dernière cellule télécharge une archive contenant `best.pt`, `last.pt`, `training-run.json`, `train-tune.csv` et le manifeste. Elle ajoute le checkpoint périodique et son empreinte lorsqu’il est disponible. Pour étendre un pilote terminé, téléverser son `best.pt` et son reçu dans le panneau Fichiers, puis renseigner `PREVIOUS_BEST`, `PILOT_RECEIPT` et `TRUSTED_SHA256` avec un nouveau `RUN_NAME`. Pour reprendre un run interrompu, récupérer son checkpoint d’époque et son reçu de progression avant la fermeture de la session. [Import et cycle de vie d’une session Colab](https://research.google.com/colaboratory/faq.html)

## Résultats du pilote Colab

Le pilote Tesla T4 a exécuté deux epochs sur 384 photos et évalué 128 photos de réglage. Le reçu indique 21,23 images d’entraînement par seconde, validation incluse dans le temps par epoch. La deuxième epoch donne 2,75 % de rappel boîte et 2,20 % de rappel masque, avec 1,29 % et 0,54 % de mAP50. Ces mesures Ultralytics sont propres au réglage du pilote. Le comparatif COCO de livraison doit utiliser le même protocole pour toutes les variantes.

Les trois poids exportés et les empreintes des partitions concordent avec le reçu et l’audit. Le [contrôle FastAPI du pilote](results/vehide-colab-pilot-fastapi.json), sur une photo de réglage au seuil de diagnostic de 0,10, a livré une boîte, un masque et une décision en revue humaine avec citations valides. Le pilote reste désactivé dans la configuration de livraison. [Mesures et reçu publiables](results/vehide-colab-pilot.json)

Coller [la cellule de prolongement](notebooks/claimlens_vehide_extend_colab.py) à la fin du notebook Colab, dans la session du pilote. La cellule reprend `best.pt`, réutilise le ZIP VehiDE v1 et convertit 3 000 photos d’entraînement avec les 128 mêmes photos de réglage. Elle exécute 20 nouvelles epochs à 640 px avec le batch de départ de 8 et sauvegarde un checkpoint par epoch. La vue d’entraînement exclut les 470 photos réservées. Télécharger le ZIP final et conserver son `training-run.json` avec `best.pt`. La provenance est vérifiable par l’empreinte du pilote, la configuration d’entraînement et les empreintes des partitions.

## Qualification finale

L’archive Colab v2 contient deux poids vérifiés, le manifeste 3 000/128/470 et les mesures des 20 epochs. Sur les 128 photos de réglage, l’epoch 20 atteint 30,34 % de rappel et 30,43 % de mAP50 pour les boîtes, puis 24,80 % de rappel et 26,17 % de mAP50 pour les masques. Ce sont les métriques d’entraînement Ultralytics. [Reçu Colab et courbes par epoch](results/yolo11-colab-training.json)

La qualification a comparé `best.pt` et `last.pt` sur ces 128 photos avec les seuils 0,10, 0,15, 0,20, 0,25, 0,30, 0,40 et 0,50. Le choix maximise le F1 par catégorie des masques à IoU 0,50, puis le F1 des boîtes et la mAP50–95 des masques en cas d’égalité. `best.pt` à 0,20 donne 23,74 % de F1 masque et 27,70 % de F1 boîte sur le réglage. Le gel enregistre le poids, le protocole et les artefacts de réglage des trois modèles avant le test. [Grille de sélection](results/yolo11-tune.json) · [Reçu de gel](results/yolo11-qualification-lock.json)

Avec le poids retenu au seuil de 0,20, FastAPI a servi trois boîtes et trois masques sur une photo de développement. Le contrôle vérifie le schéma, le graphe, les citations, le signal SSE terminal et le routage en revue humaine. Sur deux autres photos de développement avec masques effectivement prédits, Qwen3-VL 2B Q4_K_M a dépassé le budget de 25 s dans les deux bras, VLM seul et guidé. Le contrôle de disponibilité utilise llama.cpp b8500, quatre threads et 192 jetons par image au maximum, pendant la préparation locale du jeu réservé. Le VLM reste désactivé par défaut et le juge reste un outil d’évaluation hors ligne. [FastAPI et SSE](results/yolo11-final-fastapi.json) · [Contrôle VLM](results/yolo11-final-guided-vlm.json)

Les trois modèles ont traité les **470 photos réservées**, qui contiennent 1 209 régions de dommage annotées. Le tableau compare la localisation toutes catégories confondues. Précision, rappel et F1 utilisent l’IoU 0,50. Les temps mesurent la latence d’inférence par image, en passages successifs sur le même CPU à 640 px.

| Variante | Seuil | Précision | Rappel | F1 | mAP50 | mAP50–95 | Latence médiane / P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| YOLO11s-seg, boîtes | 0,20 | 51,98 % | 26,05 % | 34,71 % | 31,09 % | 15,68 % | 443 / 738 ms |
| YOLO11s-seg, masques | 0,20 | 46,86 % | 23,49 % | 31,29 % | 24,62 % | 10,63 % | même inférence |
| YOLO-World, boîtes | 0,25 | 12,82 % | 1,65 % | 2,93 % | 2,62 % | 0,93 % | 347 / 601 ms |
| ColCar, boîtes | 0,25 | 29,70 % | 22,75 % | 25,76 % | 17,81 % | 9,26 % | 1 219 / 1 692 ms |
| ColCar, masques | 0,25 | 24,51 % | 18,78 % | 21,26 % | 12,19 % | 5,62 % | même inférence |

Au seuil commun de 0,25, YOLO11 obtient 32,15 % de F1 boîte et 29,66 % de F1 masque. Le profil de démonstration retient le seuil gelé de 0,20 pour produire des indices visuels destinés à la revue. Le faible rappel empêche de conclure à une absence de dommage. Le jeu ne comprend pas de photos confirmées sans dommage. YOLO-World fournit des boîtes dans cette comparaison. ColCar a traité le même test après rétablissement de sa dépendance locale ONNX 1.20.1, avec son export et son seuil gelés. Le recouvrement de ses données d’entraînement avec VehiDE demeure inconnu. [Comparatif JSON et exemples anonymisés](results/vehide-final-comparison.json) · [CSV](results/vehide-final-comparison.csv)

L’exemple anonymisé 2 contient une pièce manquante correctement localisée, avec des IoU de 0,84 pour la boîte et le masque. Dans l’exemple 4, une prédiction de cette catégorie obtient une IoU boîte de 0,40 malgré une confiance de 0,62. L’exemple 1 contient un dommage de cette catégorie manqué au seuil choisi. Les superpositions et prédictions individuelles restent hors Git. [Détail YOLO11](results/yolo11-test.json) · [YOLO-World](results/yolo-world-test.json) · [ColCar](results/colcar-test.json)

## Lancer le premier checkpoint GPU sur Kaggle

1. Créer un notebook **privé** dans [Kaggle Code](https://www.kaggle.com/code) et importer [le notebook ClaimLens](notebooks/claimlens_vehide_training.ipynb).
2. Dans **Add Input**, ajouter **VehiDE Dataset: Automatic vehicle damage detection** de `hendrichscullen`. Utiliser la version 1. [Source VehiDE](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection)
3. Dans **Settings**, sélectionner un GPU NVIDIA, par exemple **T4**, et activer **Internet** pour les dépendances et le poids Ultralytics. Si l’option GPU est grisée, vérifier le compte dans **Account → Phone Verification**. [Guide Kaggle](https://www.kaggle.com/docs/notebooks) · [Vérification et accès GPU](https://www.kaggle.com/product-feedback/268333)
4. Cliquer sur **Save Version → Save & Run All**. Le pilote utilise 384 images d’entraînement, 128 de réglage, 640 px, deux epochs et un batch de huit sur un seul GPU. Vérifier le nom du GPU dans la première cellule et attendre le reçu d’entraînement.
5. Conserver l’export `claimlens-output/exports/pilot-s640/` de la version privée. Il contient `best.pt`, `training-run.json` et `train-tune.csv`. Garder les poids dans un emplacement local hors Git. Les checkpoints périodiques se trouvent dans `claimlens-output/runs/pilot-s640/weights/`.

Le notebook refuse de démarrer sans CUDA. Il installe Ultralytics 8.4.233 et vérifie l’empreinte de `yolo11s-seg.pt` ou du modèle plus léger `yolo11n-seg.pt` avant le premier chargement. Les poids de départ officiels restent des modèles génériques. [YOLO11](https://docs.ultralytics.com/models/yolo11) · [Poids officiels v8.3.0](https://github.com/ultralytics/assets/releases/tag/v8.3.0)

Ultralytics distribue son logiciel et ses modèles sous AGPL-3.0 et propose un régime Entreprise. Consigner le régime choisi pour toute distribution des poids ou du service. [Licence Ultralytics](https://www.ultralytics.com/license)

Le reçu mesure les images d’entraînement par seconde à partir du temps de chaque epoch, validation et sauvegarde comprises. Il fournit aussi le pic mémoire CUDA. Après le pilote, utiliser un nouveau `RUN_NAME` et renseigner `PILOT_RECEIPT` pour étendre l’entraînement. Choisir le nombre d’images et d’epochs à partir du débit et de la durée disponible. La valeur estimée pour dix epochs ménage 30 % de marge à résolution constante. Une comparaison à 960 px demande une mesure de débit propre. En cas de manque de mémoire, réduire le batch ou comparer YOLO11n-seg. Pour reprendre un run interrompu, attacher en entrée privée un checkpoint périodique avec son état d’optimiseur et `claimlens-progress.json`. Renseigner `RESUME`, `TRUSTED_SHA256` et `PILOT_RECEIPT` avec ces fichiers ou leur empreinte. Le script vérifie la vue, la résolution et le batch. Pour repartir du meilleur modèle avec un nouveau calendrier, utiliser `PREVIOUS_BEST` et son empreinte. [Paramètres d’entraînement et de reprise](https://docs.ultralytics.com/modes/train)

## Données et géométrie

Les annotations VehiDE v1 déclarent sept catégories. La conversion conserve les polygones en pixels, vérifie les sommets et les normalise pour YOLO. Elle écarte les images dont une annotation est inutilisable afin d’éviter qu’un dommage réel devienne un faux fond d’entraînement. Sur les deux partitions d’origine, le contrôle de l’archive a aussi relevé des PNG portant une extension JPG. La vue d’entraînement retient les JPEG conformes à la politique de conversion. Sept JPEG d’entraînement avec une orientation EXIF non identitaire ont été écartés pour éviter toute ambiguïté entre la grille de l’annotation et l’image réorientée.

La séparation conserve l’entraînement dans la partition officielle d’origine. Le réglage et le test proviennent exclusivement de la validation officielle, après filtrage interpartitions des doublons SHA-256 et dHash à distance de Hamming ≤ 4. Les 16 vues historiques sont exclues de la sélection. Les images proches au sens du filtre le sont aussi. Ce filtre ne garantit pas de séparer toutes les vues d’un même véhicule ou incident. Les six superpositions inspectées visuellement confirment des polygones alignés sur des dégâts et montrent plusieurs boîtes YOLO-World étendues à presque toute l’image.

| Vue | Images disponibles | Utilisées dans le pilote |
| --- | ---: | ---: |
| Entraînement | 10 147 | 384 |
| Réglage | 1 495 | 128 |
| Test indépendant | 470 | 0 |

Chaque classe est représentée dans le pilote et le test. Les effectifs, exclusions, empreintes et distributions figurent dans [l’audit de données](results/vehide-seg-data-audit.json). La distribution VehiDE indique Apache 2.0. Aucun négatif confirmé n’a été ajouté. Les mesures de faux positifs portent donc sur la localisation au sein de photos de dégâts. Les illustrations SVG restent séparées.

## Reproduire et comparer

Depuis la racine du dépôt, préparer un dossier hors Git. L’option `--include-test` crée une vue distincte pour la qualification finale et l’entraîneur refuse cette vue.

```powershell
python -m backend.evaluation.prepare_vehide $archiveVehiDE $vueReglage
python -m pip install pycocotools==2.0.11
python -m backend.evaluation.evaluate_vehide_seg --dataset $vueReglage --model yolo11 --weights $best --sha256 $empreinte --private $preuvesLocales --output results/yolo11-tune
```

Effectuer la sélection et fixer le seuil de confiance sur le réglage. Pour le test, utiliser le même poids, la même résolution et le même seuil avec `--split test --frozen-setup results/yolo11-tune.json`, un chemin de sortie distinct et une vue créée avec `--include-test`. Le script impose les 470 photos et l’empreinte réservée. Les métriques suivent COCO aux IoU 0,50 à 0,95. Précision, rappel et F1 utilisent le seuil opératoire verrouillé, par défaut 0,25. L’AP conserve les propositions dès 0,001 et le modèle plafonne à 30 propositions par photo. Le CSV de courbe échantillonne la précision sur la grille de rappel COCO. [COCOeval](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/cocoeval.py)

Pour le comparatif final, appliquer les mêmes commandes sur CPU à 640 px à `--model yolo11`, `--model world` et `--model colcar`, avec un fichier de réglage et un dossier privé distincts par variante. Comparer les métriques sans catégorie sur toutes les régions et exposer le sous-ensemble de classes dans les mesures par catégorie. YOLO-World fournit les boîtes. L’ajout de `--sam` et `--sam-sha256` produit une variante distincte avec des masques prédits à partir de ses boîtes, à geler indépendamment. ColCar requiert `--allow-unknown-training-overlap` pour le test et son rapport marque cette variante comme comparative. Sa provenance ne permet pas d’attester l’indépendance de ses poids.

Pour mesurer SAM, comparer une variante avec `--sam` et `--sam-sha256` à la variante native. SAM reçoit uniquement les boîtes prédites. Exécuter d’abord un petit échantillon de réglage pour estimer le coût. Enregistrer la latence sur le matériel effectivement utilisé et conserver les prédictions individuelles hors Git.

Les résultats ColCar déjà publiés couvrent le réglage. Le fichier ONNX `car_defects_model.onnx` a été récupéré à la révision `e7339008e63e60891ad7d030735561072439a362` et vérifié contre le SHA-256 LFS. Le graphe utilise des opérateurs ONNX standards, sans tenseurs externes ni checkpoint pickle tiers. ColCar déclare des poids AGPL-3.0 et un entraînement sur Car-Damage-Type-Detection-End-Game, distribué sous CC BY 4.0. La version et la liste d’images d’entraînement ne sont pas attestées dans la fiche. Le recouvrement avec VehiDE reste inconnu. [Révision ColCar](https://huggingface.co/beaunix/colcar-vision/tree/e7339008e63e60891ad7d030735561072439a362) · [Données déclarées](https://universe.roboflow.com/cardamageddetection2/car-damage-type-detection-end-game)

XCarDamage annonce un entraînement sur VehiDE. Ses poids ne servent pas de candidat indépendant sans manifeste d’entraînement vérifiable. AUTOPS publie des variantes de segmentation CarDD, avec des restrictions de licence des images et des poids PyTorch tiers. ColCar fournit un format d’inférence et une provenance mieux adaptés à la comparaison exploratoire. [XCarDamage](https://github.com/DileepreddeS/XCarDamage) · [AUTOPS](https://huggingface.co/abdullahg7/AUTOPS-yolo_models)

## Résultats réels sur le réglage

Les deux modèles ont analysé les mêmes 128 photos et 389 régions de référence, sur CPU. La comparaison ci-dessous ignore la catégorie pour permettre l’appariement de taxonomies différentes. Les JSON détaillent les catégories mappées. Les résultats par classe de YOLO-World couvrent trois classes et ceux de ColCar quatre.

| Variante | TP / FP / FN à 0,25 | Précision | Rappel | F1 | AP50 | AP50–95 | Médiane CPU |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| YOLO-World, boîtes | 4 / 41 / 385 | 8,89 % | 1,03 % | 1,84 % | 2,16 % | 0,67 % | 443 ms |
| ColCar ONNX, boîtes | 81 / 155 / 308 | 34,32 % | 20,82 % | 25,92 % | 16,19 % | 7,05 % | 1 115 ms |
| ColCar ONNX, masques | 59 / 177 / 330 | 25,00 % | 15,17 % | 18,88 % | 8,38 % | 3,17 % | même passage |

ColCar améliore la localisation sur le réglage avec 77 vrais positifs supplémentaires et 114 faux positifs supplémentaires au seuil opératoire. Il reste en dessous des objectifs du projet. Le test de 470 photos reste en réserve. Le checkpoint YOLO11-seg spécialisé ClaimLens et l’apport de SAM demandent encore le run GPU, la sélection sur réglage et la qualification indépendante. [Baseline YOLO-World](results/vehide-seg-tune-world.json) · [Repli ColCar](results/vehide-seg-tune-colcar.json) · [Scores et latences CSV](results/vehide-seg-comparison.csv)

## Contrat backend et arbitrage

Le backend sélectionne YOLO-World lorsque `CLAIMLENS_YOLO_WEIGHTS` est configurée. Pour valider l’intégration de poids YOLO11 candidats dans une session locale, renseigner `CLAIMLENS_YOLO11_WEIGHTS`, `CLAIMLENS_YOLO11_SHA256`, `CLAIMLENS_YOLO11_IMAGE_SIZE` et `CLAIMLENS_YOLO11_CONFIDENCE` avec les valeurs de la qualification. Le chargement est paresseux, vérifie le SHA-256 avant désérialisation et exige la taxonomie VehiDE. La configuration de démonstration reste celle de référence. SAM reste facultatif pour YOLO-World. Le backend utilise le masque natif de YOLO11 en mode candidat. La comparaison SAM reste expérimentale.

Pour activer le profil de démonstration qualifié, extraire le ZIP du run prolongé dans `.claimlens-models/colab-extended`, puis configurer le processus Uvicorn local depuis PowerShell. L’archive contient le reçu de provenance. Le seuil de qualification est 0,20 et provient du JSON gelé sur le réglage.

Dans le poste de qualification, `. .\.claimlens-models\colab-extended\activate-vision.ps1` configure ce profil pour le processus courant. Le script local vérifie l’empreinte du poids. Sur un autre poste, les commandes suivantes reproduisent la configuration.

```powershell
python -m pip install -r backend/claimlens/extensions/requirements-vision.txt 'ultralytics==8.4.233'
$modele = Resolve-Path .claimlens-models/colab-extended
$recu = Get-Content (Join-Path $modele 'training-run.json') -Raw | ConvertFrom-Json
$reglage = Get-Content results/yolo11-tune.json -Raw | ConvertFrom-Json
$poids = Join-Path $modele 'best.pt'
if ((Get-FileHash $poids -Algorithm SHA256).Hash -ne $recu.best_sha256 -or $recu.best_sha256 -ne $reglage.protocol.weights_sha256) { throw 'Empreinte du poids différente du reçu ou du réglage.' }
$env:CLAIMLENS_YOLO11_WEIGHTS = $poids
$env:CLAIMLENS_YOLO11_SHA256 = $recu.best_sha256
$env:CLAIMLENS_YOLO11_IMAGE_SIZE = "$($reglage.protocol.image_size)"
$env:CLAIMLENS_YOLO11_CONFIDENCE = "$($reglage.protocol.operating_confidence.ToString([CultureInfo]::InvariantCulture))"
$env:CLAIMLENS_VISION_GUIDED = 'false'
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Avant la bascule, exécuter `python -m backend.evaluation.verify_vision_delivery --yolo11 --photo $photoReglage --weights $poids --digest $recu.best_sha256 --image-size 640 --confidence $env:CLAIMLENS_YOLO11_CONFIDENCE --output results/yolo11-final-fastapi.json`. Choisir une photo de développement avec boîte et masque effectivement prédits au seuil gelé. Conserver la configuration stable si la comparaison indépendante et ce contrôle ne justifient pas le changement.

Les boîtes et masques se rapportent à la grille de présentation de l’image après application de l’orientation EXIF. La source reste l’original immuable. Les masques RLE partagent les dimensions de l’image analysée. `extractor: yolo11-seg` et `model_id` distinguent la provenance. Un masque lié à une détection reprend son score non calibré.

Les boîtes et masques restent des candidats géométriques. Le moteur ne déduit pas la zone du véhicule de la position de la boîte. La garde VLM écarte les textes hors sujet avant mise en cache. Une zone issue du VLM sur un dossier téléversé reste non comparable pour l’arbitrage. Les cas synthétiques du catalogue gardent leur corroboration par pièces vérifiées. [Rejeu des sorties VLM réelles](results/vehide-vlm-guard-replay.json)

`CLAIMLENS_VISION_GUIDED=true` active le guidage facultatif pour un fournisseur acceptant plusieurs images par requête. Le backend lui transmet la photo entière orientée et jusqu’à deux régions prédites par YOLO11. Le masque affine le découpage lorsque sa grille correspond à la photo. Une catégorie compatible et une IoU de boîte d’au moins 0,5 sont requises pour publier le contexte. Les champs `vehicle_part` et `unverified_vehicle_zone` restent des attributs d’observation. En cas d’échec du VLM, les boîtes et masques sources restent disponibles. La décision continue d’utiliser les preuves validées par les règles déterministes.

L’essai apparié a utilisé les deux premières photos avec masque prédit parmi 32 vues supplémentaires, distinctes de l’entraînement, des 128 vues de réglage et du test réservé. Trois photos ont été examinées par YOLO11 au seuil diagnostique de 0,10. Qwen3-VL 2B Q4_K_M a effectué les deux passages par photo sur le CPU local via llama.cpp b8500. Aucune des quatre analyses n’a publié de contexte validé. Les médianes d’étape observées sont de 100,64 s pour le VLM seul et de 114,13 s avec guidage. Cet essai ne démontre aucun gain exploitable et le guidage reste désactivé par défaut. [Résultats appariés](results/vehide-colab-pilot-guided-vlm.json)

Le [contrôle FastAPI réel](results/vision-api-smoke.json) utilise une photographie VehiDE dans un dossier de vérification synthétique. Il vérifie le schéma de preuves, les citations, le graphe, les SSE et la revue humaine. Les nouveaux tests contrôlés vérifient aussi la livraison RLE de l’adaptateur candidat, son orientation et son comportement avec des poids invalides. Pour contrôler ensuite un checkpoint spécialisé réel, exécuter `backend.evaluation.verify_vision_delivery --yolo11` avec une photo de développement qui produit une boîte et un masque.

Le contrat OpenAPI 1.0.0 et les champs frontend restent identiques. [Synchronisation frontend](FRONTEND_SYNC.md)

## Transmission des poids

Pour le coéquipier, préparer un dossier de transfert hors Git avec le checkpoint retenu, `training-run.json`, `manifest.json`, `train-tune.csv`, le rapport de qualification et le SHA-256 du poids. Le destinataire vérifie l’empreinte avec `Get-FileHash -Algorithm SHA256 <poids>` avant de configurer le service. Le dossier exclut les photos, annotations, prédictions individuelles et secrets. Le ZIP d’entraînement reste en stockage séparé du dépôt et du contexte de construction Docker.

Avant de fournir des poids au jury ou de les redistribuer, confirmer le régime de licence avec l’équipe. Ultralytics applique par défaut l’AGPL-3.0 aux poids entraînés et documente les obligations de source correspondante. Sous ce régime, joindre les notices, le texte de licence et une voie d’accès au code source correspondant, y compris les scripts et la configuration d’entraînement. Pour une livraison propriétaire, se référer aux conditions de la licence Enterprise applicable. En l’absence de régime de redistribution confirmé, transmettre les résultats agrégés, le protocole et les empreintes. [Conditions Ultralytics](https://www.ultralytics.com/license) · [Texte AGPL-3.0](https://github.com/ultralytics/ultralytics/blob/main/LICENSE)
