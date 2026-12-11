param(
    [string]$ModelRoot,
    [ValidateSet('medium', 'small')][string]$Whisper = 'medium',
    [string]$YoloDirectory
)

$claimLensRepo = Split-Path -Parent $PSScriptRoot
if ($ModelRoot) {
    $paths = @{
        Whisper = Join-Path $ModelRoot "whisper-$Whisper"
        Encoder = Join-Path $ModelRoot 'bge-encoder'
        Reranker = Join-Path $ModelRoot 'bge-reranker'
        Tessdata = Join-Path $ModelRoot 'tessdata'
    }
    if (-not $YoloDirectory) { $YoloDirectory = Join-Path $ModelRoot 'yolo11' }
} else {
    $paths = @{
        Whisper = Join-Path $env:TEMP "ClaimLens-whisper-$Whisper"
        Encoder = Join-Path $env:TEMP 'ClaimLens-bge/bge-large-en-v1.5'
        Reranker = Join-Path $env:TEMP 'ClaimLens-bge/bge-reranker-v2-m3'
        Tessdata = Join-Path $env:TEMP 'ClaimLens-tessdata'
    }
    if (-not $YoloDirectory) { $YoloDirectory = Join-Path $claimLensRepo '.claimlens-models/colab-extended' }
}
$paths.Yolo = $YoloDirectory
foreach ($key in @($paths.Keys)) {
    if (-not (Test-Path -LiteralPath $paths[$key] -PathType Container)) {
        throw "Dossier de modèle introuvable : $($paths[$key])"
    }
    $paths[$key] = (Resolve-Path -LiteralPath $paths[$key]).Path
}
$checkpoint = Join-Path $paths.Yolo 'best.pt'
$digest = '05dbadd49b481f895f539467b12fee8d2d566a58554aaabe2796301462919830'
if ((Get-FileHash -LiteralPath $checkpoint -Algorithm SHA256 -ErrorAction Stop).Hash -ne $digest) {
    throw 'Empreinte différente du checkpoint YOLO11 qualifié.'
}

$env:CLAIMLENS_HOST_YOLO11 = $paths.Yolo
$env:CLAIMLENS_HOST_WHISPER = $paths.Whisper
$env:CLAIMLENS_WHISPER_VARIANT = $Whisper
$env:CLAIMLENS_HOST_TESSDATA = $paths.Tessdata
$env:CLAIMLENS_HOST_BGE_ENCODER = $paths.Encoder
$env:CLAIMLENS_HOST_BGE_RERANKER = $paths.Reranker
$env:CLAIMLENS_YOLO11_WEIGHTS = $checkpoint
$env:CLAIMLENS_YOLO11_SHA256 = $digest
$env:CLAIMLENS_YOLO11_IMAGE_SIZE = '640'
$env:CLAIMLENS_YOLO11_CONFIDENCE = '0.20'
$env:CLAIMLENS_WHISPER_MODEL = $paths.Whisper
$env:CLAIMLENS_WHISPER_LANGUAGE = 'fr'
$env:CLAIMLENS_TESSDATA = $paths.Tessdata
$env:CLAIMLENS_BGE_ENCODER = $paths.Encoder
$env:CLAIMLENS_BGE_RERANKER = $paths.Reranker
$env:CLAIMLENS_ML_DEVICE = 'cpu'
$env:CLAIMLENS_VISION_URL = ''
$env:CLAIMLENS_VISION_PROVIDER = 'openai'
$env:CLAIMLENS_VISION_GUIDED = 'false'
$env:CLAIMLENS_GEMINI_EXPERIMENT = '0'
$env:HF_HUB_OFFLINE = '1'
$env:YOLO_AUTOINSTALL = 'false'
if (-not $env:OMP_NUM_THREADS) { $env:OMP_NUM_THREADS = '4' }
if (-not $env:MKL_NUM_THREADS) { $env:MKL_NUM_THREADS = '4' }
