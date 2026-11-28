# התקנת מנוע זיהוי הדוברים DiariZen בסביבה נפרדת (‎.venv-diarizen).
#
# למה סביבה נפרדת: המנוע דורש גרסה ישנה של ספריית הדוברים (3.1), והשרת עובד
# עם החדשה (4). שתיהן אינן יכולות לשבת יחד. השרת מפעיל את המנוע כתוכנית נפרדת.
#
# ההתקנה נעשית עם uv, שמחבר חבילות מהמחסן המשותף במקום להעתיק אותן —
# כך מנוע החישוב הכבד אינו תופס מקום פעמיים בכונן.
#
# רישיון: קוד המנוע חופשי, אבל קובץ המודל מותר לשימוש לא־מסחרי בלבד (CC BY-NC 4.0).
param(
    # הגרסה של קוד המנוע שנבדקה ועבדה (28.11.2026)
    [string]$Commit = "844f5555b0a98acd0931511fc641a8c5b8ba92c7"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $RepoRoot ".venv-diarizen"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
$Src = Join-Path $Venv "src"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "uv was not found. Install it first: https://docs.astral.sh/uv/"
}

if (-not (Test-Path -LiteralPath $VenvPython)) {
    uv venv $Venv --python 3.12
}

if (-not (Test-Path -LiteralPath (Join-Path $Src "pyproject.toml"))) {
    git clone https://github.com/BUTSpeechFIT/DiariZen.git $Src
}
git -C $Src fetch --quiet origin
git -C $Src checkout --quiet $Commit

uv pip install --python $VenvPython torch==2.8.0 torchaudio==2.8.0 `
    --index-url https://download.pytorch.org/whl/cu128

uv pip install --python $VenvPython `
    "numpy==1.26.4" einops h5py joblib librosa pyyaml scipy soundfile tabulate toml `
    torchinfo tqdm accelerate "asteroid-filterbanks>=0.4" "lightning>=2.0.1" `
    "omegaconf>=2.1,<3.0" "pyannote.core==5.0.0" "pyannote.database==5.1.3" `
    "pyannote.metrics==3.2.1" "pyannote.pipeline==3.0.1" "pytorch_metric_learning>=2.1.0" `
    rich semver "speechbrain>=0.5.14" tensorboardX "torch_audiomentations>=0.11.0" `
    torchmetrics huggingface_hub

# ספריית הדוברים המצורפת למנוע, ואז המנוע עצמו — בלי לגרור גרסאות אחרות
uv pip install --python $VenvPython --no-deps -e (Join-Path $Src "pyannote-audio")
uv pip install --python $VenvPython --no-deps -e $Src

& $VenvPython -c "import torch; from diarizen.pipelines.inference import DiariZenPipeline; print('cuda:', torch.cuda.is_available())"
Write-Host "DiariZen is ready in $Venv" -ForegroundColor Green
