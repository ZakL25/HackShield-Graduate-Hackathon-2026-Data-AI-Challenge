# ClaimLens — Qualification audio, vision contextuelle et juge

## Protocole et isolation

La référence locale est `cc5fd5b3aea9a0c287c39a7b1b44144e6ddf6e05`. Les mesures précédentes sur les 200 dossiers réservés restent attachées à `87e8ab0`. Cette campagne utilise des déclarations françaises nouvelles, des photos du réglage VehiDE et des cas synthétiques de revue rédigés séparément. Le test VehiDE de 470 photos reste hors de ces expériences.

Toutes les inférences ont lieu sur le poste Intel i7 sans CUDA. Whisper utilise CTranslate2 en int8 et quatre threads. Les deux serveurs llama.cpp b8500 utilisent chacun trois threads et des poids Q4_K_M, avec un plafond de 384 tokens image. Les temps sont des latences murales observées, avec une partie des travaux concurrents sur la machine. Les rapports séparent le premier dossier des passages suivants lorsque le protocole le permet. Le coût d’API externe est nul. La consommation électrique locale reste inconnue.

## Audio

Le [corpus de contrôle](backend/evaluation/whisper_french_corpus.py) contient 24 déclarations écrites à la main. Le premier rendu eSpeak NG 1.52.0 a été écarté après un contrôle d’intelligibilité. Tiny a obtenu 106,63 % de WER sur ce premier rendu. Le lot de comparaison utilise les mêmes textes, rendus de nouveau avec Piper 1.9, les voix Gilles et Siwis et trois vitesses, en conservant les annotations et les règles d’extraction déjà figées. Les mesures caractérisent ce corpus synthétique. Un enregistrement humain en conditions réelles constitue un autre domaine de validation. [Piper](https://github.com/OHF-Voice/piper1-gpl) · [Gilles](https://huggingface.co/rhasspy/piper-voices/blob/main/fr/fr_FR/gilles/low/MODEL_CARD) · [Siwis](https://huggingface.co/rhasspy/piper-voices/blob/main/fr/fr_FR/siwis/medium/MODEL_CARD)

Chaque variante Whisper transcrit le même signal avec l’indice de langue française. Deux extracteurs lisent chaque transcription, l’ancien à `cc5fd5b` et le nouveau. Les mesures de WER portent sur la transcription seule. L’exactitude des faits exige une seule valeur correcte par champ attendu. Les valeurs supplémentaires, les omissions et les activations sur un champ absent sont comptées séparément. Le passage sur le texte de référence contrôle la grammaire d’extraction en retirant les erreurs de transcription.

Les 24 enregistrements totalisent 202 secondes, avec 56 faits attendus et 16 champs attendus absents. Les chiffres de latence sont par enregistrement et incluent la première inférence dans le calcul du P95.

| Whisper | WER | Ancien extracteur | Nouvel extracteur | Premier fichier | Médiane à chaud | P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| tiny | 29,92 % | 8/56 | 23/56 (41,07 %) | 3,09 s | 3,14 s | 5,27 s |
| small | 7,95 % | 17/56 | 47/56 (83,93 %) | 23,43 s | 11,90 s | 23,43 s |
| medium | 4,92 % | 19/56 | 52/56 (92,86 %) | 42,20 s | 20,03 s | 42,20 s |

Medium atteint l’objectif sur ce corpus. Il retrouve 19 dates sur 19, 17 montants sur 19 et 16 zones sur 18. Un montant de 742 € est transcrit puis extrait comme 642 €. Trois faits sont omis. Aucune des trois variantes ne produit de faux signal sur les 16 champs absents avec le nouvel extracteur. Small fournit le compromis CPU plus rapide. Les taux historiques de 52 % de faits exacts et de 15,45 % de WER proviennent d’un corpus différent. [Agrégats JSON](results/whisper-french-independent.json) · [Mesures CSV](results/whisper-french-independent.csv)

En entrée texte, l’extracteur passe de 18 à 55 faits exacts sur 56. Il omet la zone « avant gauche » dans une déclaration qui décrit un pare-chocs fendu. Les 16 champs absents ne déclenchent aucune alerte. [Contrôle sur texte](results/whisper-french-reference-text.json)

L’extracteur traite les montants et centimes chiffrés ou en toutes lettres, les dates complètes françaises et les zones composées. Il conserve le texte source et les bornes horodatées si un fait traverse une courte frontière de segment. La provenance administrative, la négation et l’incertitude font partie des règles d’abstention. Les faits audio restent des candidats à corroborer. Le contrat et l’arbitrage métier gardent leurs rôles actuels.

L’opérateur peut sélectionner un checkpoint local via `CLAIMLENS_WHISPER_MODEL` et, pour des déclarations connues comme françaises, fixer `CLAIMLENS_WHISPER_LANGUAGE=fr`. Le client API n’a aucun paramètre supplémentaire. Les conversions Systran déclarent la licence MIT. [Whisper small](https://huggingface.co/Systran/faster-whisper-small) · [Whisper medium](https://huggingface.co/Systran/faster-whisper-medium)

Pour reproduire les mesures avec les voix et checkpoints déjà provisionnés localement, utiliser un nouveau dossier de sortie et garder les WAV hors Git.

```powershell
python -m backend.evaluation.compare_whisper_fr --piper $gilles $siwis --private $preuvesAudio --output $rapportAudio --models "tiny=$tiny" "small=$small" "medium=$medium"
```

## Vision et corroboration

L’évaluation contextuelle utilise les quatre premières photos de la sélection de réglage VehiDE et une image synthétique négative avec texte incrusté. Les catégories de référence des dommages viennent des annotations VehiDE. La pièce visible et la position avant/arrière viennent d’une inspection indépendante. Un cadrage serré ne permet pas de choisir une extrémité sur deux des images. Les modèles répondent au même prompt et au même schéma, à partir de l’image seule.

Avec une limite de 110 s par appel, Qwen a répondu sur trois des quatre photos. Il a correctement nommé deux pièces et n’a produit aucune catégorie de dommage corroborée par les annotations. Il a suraffirmé la position physique sur une vue. Le témoin synthétique a été correctement traité sans signal de dommage. Gemma n’a rendu aucune réponse exploitable dans le délai sur les quatre photos et le témoin. Le défaut de réponse mesure une limite de latence dans cette configuration CPU. [Résultats Qwen](results/context-vision-qwen2b.json) · [Résultats Gemma](results/context-vision-gemma4b.json)

Une relance de Gemma sur la première photo a également dépassé la limite étendue à 300 s. Cette relance concerne une seule image et n’entre pas dans les résultats comparatifs. Les essais ne justifient pas un changement de VLM de référence. [Relance Gemma](results/context-vision-gemma4b-probe.json)

Le backend peut recevoir une catégorie et une région VLM normalisée, via `CLAIMLENS_VISION_REGIONS=true`. La région est validée et convertie dans la grille EXIF de l’image analysée. Une catégorie compatible et un recouvrement IoU d’au moins 0,5 permettent de lier cette observation à une détection. Un tel lien reste géométrique. Il ne rend pas la zone physique fiable pour l’arbitrage. La configuration autonome du nouveau modèle de vision reste expérimentale. Le checkpoint YOLO11-seg en attente fera l’objet de la qualification décrite dans [le protocole GPU](VISION_GPU.md).

Les poids Gemma suivent les conditions Gemma. Les poids Qwen3-VL GGUF sont distribués sous Apache 2.0. Les comparaisons démarrent des serveurs OpenAI-compatibles sur des adresses de boucle locale numériques. Le banc refuse les hôtes distants, les redirections, les proxies et les identifiants. [Gemma 3](https://ai.google.dev/gemma/docs/core/model_card_3) · [Conditions Gemma](https://ai.google.dev/gemma/terms) · [Qwen3-VL 2B](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF)

## Juge et citations

Le juge lit dix mini-dossiers synthétiques annotés à la main sur quatre axes. Les annotations déterminent séparément la pertinence des preuves, la pertinence des clauses citées, l’exactitude de l’explication et la conformité de la conclusion. La référence comprend volontairement des erreurs partielles et des incohérences. L’accord est calculé sur dix cas par axe. Les échecs de format sont visibles, de même que les faux accords et faux rejets. Ce petit jeu mesure la capacité de revue dans ce protocole.

| Juge | Preuves | Clauses | Explication | Conclusion | Accord global |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen3-VL 2B | 8/10 | 7/10 | 6/10 | 6/10 | 27/40 |
| Gemma 3 4B | 8/10 | 7/10 | 8/10 | 4/10 | 27/40 |

Qwen a approuvé les 40 critères. Gemma a rejeté trois des 13 critères incorrects et a également rejeté trois conclusions correctes. La latence médiane observée est de 11,60 s pour Qwen et de 43,84 s pour Gemma. Le score global masque les faux accords, qui importent pour la publication de décisions. [Mesures Qwen](results/judge-qwen2b.json) · [Mesures Gemma](results/judge-gemma4b.json)

Le juge reste un outil d’évaluation hors ligne. La publication et la lecture de décisions utilisent une vérification déterministe des références. Chaque clause publiée correspond à une conclusion. Chaque citation requise est présente et chaque assertion reprend exactement un constat validé. Les résultats initiaux et l’OpenAPI restent identiques.

Avec un `llama-server` local déjà démarré, les deux évaluations utilisent l’URL complète sur la boucle locale. Le fichier `$sortieBrute` reste hors Git dans chacun des deux appels.

```powershell
python -m backend.evaluation.run_local_judge --url $urlLocale --model $alias --private $sortieBrute --output $rapportJuge
python -m backend.evaluation.run_context_vision --url $urlLocale --model $alias --dataset $vueReglage --checkpoint $gguf --private $sortieVisuelleBrute --output $rapportVision
```

## Vérification du backend

Les 68 tests passent, dont les quatre cas officiels et les dix nouveaux contrôles de la transcription, de la fusion visuelle et des citations. Ruff et la construction Docker passent. Le snapshot OpenAPI généré conserve son empreinte canonique `d12fd1a7917b3fd75c9cda02e2be9f8c43d528db74456736864168113bb8bf1b`. Les mesures historiques restent consultables dans leurs artefacts d’origine.
