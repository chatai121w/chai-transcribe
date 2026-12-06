# ===========================================
#  שרשרת לילה (06.12.2026): המבחן הגדול בארבעת המנועים, ואחריו האימון הגדול.
# ===========================================
#  רץ כתהליך נפרד (Start-Process), כך שהוא ממשיך גם אם השיחה עם קלוד נסגרת.
#  עבודה כבדה בכרטיס המסך — אחת בכל פעם: קודם המדידה, ורק כשהיא נגמרת — האימון.
#  יומן: logs\night-chain.log
# ===========================================
param(
    [string]$Until = "11:00",
    [string]$JobName = "night-20261206-12k",
    [string]$DataDir = "D:\datasets\daf-yomi-train-12k"
)
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
$log = Join-Path $root "logs\night-chain.log"
function Note([string]$text) { Add-Content -Path $log -Value ("{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $text) -Encoding utf8 }

Set-Location $root
Note "התחלה: המבחן הגדול בארבעת המנועים, ואחריו אימון $JobName עד $Until"
$engines = @(
    @("ivrit-ai/whisper-large-v3-turbo-ct2", "מהיר-רגיל"),
    @("lora:night-20261201-1215", "מאומן-שני"),
    @("lora:night-20261201-0221", "מאומן-ראשון"),
    @("ivrit-ai/whisper-large-v3-ct2", "מדויק-רגיל")
)
foreach ($e in $engines) {
    Note "מודד: $($e[1])"
    & $py -I scripts\test24_benchmark.py --model $e[0] --label $e[1] *>> (Join-Path $root "logs\test24.log")
    Note "סיים: $($e[1]) (קוד $LASTEXITCODE)"
}
& $py -I scripts\test24_benchmark.py --table *>> $log

if (-not (Test-Path (Join-Path $DataDir "train.jsonl"))) { Note "חומר האימון לא נמצא ב-$DataDir — האימון לא התחיל (הדיסק החיצוני מחובר?)"; exit 1 }
Note "מתחיל אימון"
& $py -I scripts\night_train.py --until $Until --save-memory --min-gpu-free-mb 3300 --gpu-fraction 0.42 `
    --min-ram-gb 4 --min-disk-gb 6 --wait-minutes 240 --data-dir $DataDir --job-name $JobName *>> (Join-Path $root "logs\night-train-$JobName.log")
Note "האימון הסתיים (קוד $LASTEXITCODE)"
