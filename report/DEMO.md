# ClaimLens — Démonstration de six minutes
Équipe : **Overfitting Club** — Zakaria Abderrahmane LAABID et Hala BENRHERBAL.

## Préparer une copie de démonstration
Depuis la racine, avec Docker Desktop ouvert :
```powershell
$env:BACKEND_PORT="8002"
$env:FRONTEND_PORT="3101"
docker compose -p claimlens-demo up --build -d --wait
docker compose -p claimlens-demo ps
```
Ouvrir http://localhost:3101. Ce projet distinct crée son propre volume SQLite.
Ne pas supprimer le volume de travail ni l’audit de l’équipe. Pour rejouer depuis
un état vierge, choisir un autre nom de projet et d’autres ports libres.

Sans Docker : garder le backend démarré sur 8000 ; dans frontend exécuter
`npm.cmd ci`, `npm.cmd run build`, puis `npm.cmd run start`.
Pour isoler l’audit Python, choisir un **nouveau** CLAIMLENS_STATE_DIR avant Uvicorn.
Ne pas changer le répertoire d’un processus déjà lancé.

Les modèles optionnels ne sont pas installés dans l’image minimale. Pour montrer
une vraie inférence YOLO/Whisper, faire configurer les poids par A avant la répétition
(VISION_GPU.md et backend/claimlens/extensions/README.md). Vérifier les statuts des
étapes après exécution : configured seul ne prouve pas une inférence réussie.
Ne pas télécharger des poids pendant la soutenance.

Préparer frontend/demo_inputs/devis-syn-002.txt. Importer les quatre cas officiels
dans le registre si le temps d’introduction est limité. Préférer une base de démo
neuve, afin que version 1 signifie bien analyse initiale.

## Déroulé
| Temps | Action | Message et résultat à montrer |
| --- | --- | --- |
| 00:00–00:30 | Bureau et registre | « Chaque décision montre ses preuves, les blocages et son historique. » L’illustration automobile est un repère, pas une détection. |
| 00:30–01:30 | SYN-001, Lancer l’analyse | Étapes SSE réelles ; décision couverte, automatique, 1 550 EUR ; citer C-01/C-05, ouvrir une source, puis la carte des preuves et le projet de courrier. |
| 01:30–03:00 | SYN-002 | Revue humaine, C-03, QUOTE_MISSING. Ajouter le devis préparé. Replay v1/v2 : le devis ne manque plus, mais PHOTO_UNUSABLE persiste car le SVG officiel décrit un pare-chocs intact. Ne pas annoncer une acceptation. |
| 03:00–04:00 | SYN-003 | Revue fraude, C-04, contributions de montant/date. Le score n’est pas une probabilité. Dans « Et si ? », remplacer le montant déclaré par celui du devis et comparer, sans publier de version. |
| 04:00–04:45 | SYN-004 puis Red Team | Non couvert, C-02, risque faible. Lancer les contrôles synthétiques ; montrer mode controlled et résultat réellement reçu. Aucun score de robustesse VLM réel n’en découle. |
| 04:45–06:00 | Évaluation | Historique 200 dossiers, moteur gelé 87e8ab0 ; exactitude 75 %, limites audio ; campagne audio 24 clips distincte, RAG, juge passif. Vision : réglage 128 photos, qualification 470 en attente tant que l’artefact n’est pas reçu. |

## Si le jury demande une correction
SYN-003 → Décision → Correction humaine documentée.
Choisir la preuve du montant déclaré, le champ montant, la valeur du devis,
une justification explicite, une observation corrigée et la source_ref du devis
présent dans le dossier. Publier crée une version ; Replay montre l’intervention.
Une simulation et une correction publiée ont des effets différents.

## Repli et transparence
- Une panne API reste une erreur ; ne pas activer des fixtures pour la masquer.
- En cas d’interruption SSE, le polling relit le run ; attendre la version publiée.
- Les médias originaux restent consultables sans modèles optionnels.
- L’absence de masque réel est affichée ; ne pas transformer une annotation SVG en prédiction.
- Le courrier est un projet. Télécharger le texte ou imprimer en PDF via le navigateur.
- Captures réelles disponibles après les tests dans frontend/test-results/ (non versionnées).
- Une vidéo de secours n’est pas incluse : si souhaitée, l’enregistrer pendant une répétition réelle.

## Après réception de la qualification
Ajouter uniquement les agrégats publics validés dans results/yolo11-test.json
(et CSV), en gardant les données privées hors Git. Le schéma de la campagne vision
contient split, photos, completed, reference_regions, protocol, metrics et latency.
Les métriques de boîtes/masques sont sous metrics, avec tp/fp/fn, precision,
recall, map50 et map50_95. Le JSON complet reste consultable même si une autre
structure est fournie. L’interface ne déclare jamais automatiquement le modèle qualifié.
En local et avec les volumes Compose en lecture seule, l’index se rafraîchit
toutes les 30 s. Pour une image Docker autonome, reconstruire le frontend
afin d’embarquer les nouveaux agrégats. Régénérer le rapport après revue.

## Rapport
ClaimLens-rapport.pdf est généré depuis les agrégats existants par
`python -m pip install -r report/requirements.txt`, puis
`python report/generate_report.py`.
sources-sha256.json contient les empreintes complètes. verification.json consigne
les vérifications de livraison ; il ne remplace pas les résultats scientifiques.
Les emails sont remis séparément aux organisateurs si demandés.

Les résultats métamorphiques sont publiés depuis les statistiques réellement
observées : lancer pytest avec --hypothesis-show-statistics, conserver sa sortie
complète, puis python report/publish_metamorphic.py chemin-du-releve.txt.
Le script refuse un bilan incomplet ou en échec. Il ne remplace pas les maxima
configurés par des effectifs prétendument exécutés.
