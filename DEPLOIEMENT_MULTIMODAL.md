# Déploiement multimodal CPU

Les modèles fonctionnent sur CPU dans les deux modes. Le profil charge les poids locaux de YOLO11-seg, Faster Whisper, BGE et les langues d’OCR. Gemini et les autres VLM restent désactivés. Le juge reste une expérience hors ligne.

## Lancement Docker avec le frontend

Dans PowerShell à la racine du dépôt, sélectionner les poids déjà qualifiés sur ce poste. La superposition Docker garde le frontend, le relais Next.js, les deux montages `results` et le volume SQLite déclarés dans le Compose de base.

```powershell
. .\scripts\Set-ClaimLensMultimodal.ps1
$env:BACKEND_PORT = '8000'
$env:FRONTEND_PORT = '3000'
docker compose -f docker-compose.yml -f compose.multimodal.yml up --build -d
```

Ouvrir `http://127.0.0.1:3000`. Le navigateur appelle le relais Next.js de même origine. Le relais contacte `http://backend:8000` sur le réseau Compose. `BACKEND_PORT` contrôle uniquement l’accès direct depuis l’hôte. Le service API et le frontend sont publiés sur la boucle locale. Les poids sont des montages en lecture seule sous `/models` et l’image ne contient aucun checkpoint. Le Compose de base démarre également seul pour une exécution légère.

Dans le profil CPU, YOLO11 utilise `best.pt` à 640 px et 0,20, avec masques natifs. Whisper Medium transcrit en français. BGE utilise `bge-large-en-v1.5` et `bge-reranker-v2-m3`. Tesseract utilise les fichiers `fra` et `eng` qualifiés. `-Whisper small` choisit le modèle alternatif au prochain démarrage. La résolution, le seuil, l’empreinte YOLO et les versions logicielles sont définis dans le profil. [Inventaire des empreintes](results/multimodal-model-manifest.json)

## Secours sous Windows

Les commandes suivantes installent les mêmes dépendances CPU dans un environnement Python 3.13 isolé. Le runtime `tesserocr` Windows fournit son moteur et utilise les fichiers de langue du profil. CairoSVG peut nécessiter Cairo natif sous Windows. Les quatre illustrations officielles ont aussi leurs annotations vérifiées et le contrôle des photographies utilise le décodeur raster.

```powershell
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.15.0+cpu' 'torchvision==0.29.2+cpu'
& $python -m pip install -r backend/requirements.txt -r backend/requirements-multimodal.txt
. .\scripts\Set-ClaimLensMultimodal.ps1
$env:CLAIMLENS_STATE_DIR = Join-Path (Get-Location) '.claimlens-state/multimodal-windows'
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Dans un second PowerShell, démarrer le frontend exact à partir de son lockfile. Le relais contacte le backend Windows sur la boucle locale.

```powershell
Set-Location frontend
npm ci
$env:CLAIMLENS_BACKEND_URL = 'http://127.0.0.1:8000'
$env:CLAIMLENS_RESULTS_DIR = (Resolve-Path '../results').Path
$env:NEXT_PUBLIC_USE_FIXTURES = 'false'
npm run build
npm run start -- --hostname 127.0.0.1 --port 3000
```

Si les modèles sont déjà installés dans un autre environnement, utiliser son exécutable Python. Le lancement ne prend pas les deux backends sur le même port. Avec un port FastAPI différent, reporter la valeur dans `CLAIMLENS_BACKEND_URL`.

## Transmission des poids

Le dossier de transfert préparé localement contient les snapshots Whisper Medium et Small, les deux modèles BGE et les fichiers Tesseract `fra` et `eng`. Vérifier `SHA256SUMS` à réception, par exemple avec `sha256sum --check SHA256SUMS` depuis ce dossier. Les notices et textes de licence accompagnent les fichiers. Les caches, photos, audio, labels et secrets sont exclus. [Whisper Medium](https://huggingface.co/Systran/faster-whisper-medium) · [Whisper Small](https://huggingface.co/Systran/faster-whisper-small) · [BGE encoder](https://huggingface.co/BAAI/bge-large-en-v1.5) · [BGE reranker](https://huggingface.co/BAAI/bge-reranker-v2-m3) · [Langues Tesseract](https://github.com/tesseract-ocr/tessdata_fast/blob/main/LICENSE)

Transmettre le `best.pt` YOLO11 à part après confirmation du régime de redistribution applicable. Le profil refuse un poids dont le SHA-256 diffère du checkpoint qualifié. [Conditions de redistribution YOLO11](VISION_GPU.md#transmission-des-poids)

```powershell
. .\scripts\Set-ClaimLensMultimodal.ps1 -ModelRoot 'D:\ClaimLens\modeles' -YoloDirectory 'D:\ClaimLens\yolo11'
```

Réutiliser ensuite les commandes Docker ou Windows du profil choisi. Les répertoires normalisés du transfert sont `whisper-medium`, `whisper-small`, `bge-encoder`, `bge-reranker` et `tessdata`.

## Contrôle de la plateforme

Exécuter le contrôle sur un volume de test ou une base locale dédiée. Le module soumet une photo de développement autorisée, un audio synthétique en français et un devis PDF scanné, vérifie les preuves et citations, observe le statut OCR de la page blanche et compare les quatre décisions officielles. L’option `--relay` passe par le vrai frontend pour les requêtes de dossier et le flux SSE. Le contrat OpenAPI et le CORS sont vérifiés directement sur FastAPI. Le rapport exporte des agrégats.

```powershell
python -m backend.evaluation.verify_multimodal_deployment `
  --url http://127.0.0.1:8000 --relay http://127.0.0.1:3000 `
  --photo $photoAutorisee --audio $audioFr --deployment docker_cpu `
  --output results/multimodal-docker-smoke.json
```

La plateforme Windows intégrée a exercé trois boîtes et trois masques, deux segments Whisper en français, une page OCR lisible et une page rejetée, cinq clauses réordonnées, les citations, le SSE et les quatre cas officiels. Le passage par le relais Next.js a terminé ce dossier en 28,33 s sur le backend préchauffé. Le contrôle direct et le contrôle relayé utilisent les mêmes pièces de test. [FastAPI direct](results/multimodal-windows-smoke.json) · [Relais Next.js](results/multimodal-windows-relay-smoke.json)

Sur ce poste, 71 tests backend et 15 tests navigateur passent. Le lint et la compilation du frontend, Ruff et la comparaison exacte d’OpenAPI passent également. L’image Docker du frontend a été construite. La construction de l’image ML était encore au téléchargement des dépendances après l’installation de PyTorch CPU. Le contrôle des inférences de livraison a donc utilisé le backend Python et le frontend Next.js sous Windows.
