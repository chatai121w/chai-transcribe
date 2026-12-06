# ===========================================
#  שרשרת אימון ההלכה (06.12.2026)
# ===========================================
#  1. מחכה שכל שיעורי ההלכה יתומללו ויתוקנו (scripts/transcribe_folder_max.py).
#  2. בונה קטעי אימון (scripts/build_halacha_clips.py) — מההלכה ומשיעורי הרב משה שפירא.
#  3. מאחד אותם עם 12,356 קטעי הגמרא (scripts/merge_training_sets.py).
#  4. מחכה שיהיה מקום בכונן ג' (האימון מנפח את קובץ הזיכרון הזמני של חלונות).
#  5. מאמן (scripts/night_train.py), ובסוף האימון רצה המדידה האוטומטית על כל המבחנים.
#  רץ כתהליך נפרד, וממשיך גם אם השיחה עם קלוד נסגרת. יומן: logs\halacha-chain.log
# ===========================================
param(
    [string]$Until = "14:00",
    [string]$JobName = "night-20261207-halacha",
    [string]$Clips = "D:\datasets\halacha-train",
    [string]$Merged = "D:\datasets\daf-halacha-train",
    [string]$Gemara = "D:\datasets\daf-yomi-train-12k",
    [double]$MinFreeGB = 12
)
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
$log = Join-Path $root "logs\halacha-chain.log"
function Note([string]$text) { Add-Content -Path $log -Value ("{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $text) -Encoding utf8 }
Set-Location $root
$env:PYTHONIOENCODING = "utf-8"

Note "התחלה: אימון $JobName עד $Until"
$lessons = Join-Path $root "benchmark_private\halacha-train"
while ($true) {
    $audio = @(Get-ChildItem $lessons -Recurse -Filter *.mp3)
    $done = @($audio | Where-Object { Test-Path (Join-Path $_.DirectoryName ($_.BaseName + ".מתוקן.txt")) })
    if ($done.Count -ge $audio.Count) { break }
    $running = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'transcribe_folder_max' }
    if (-not $running) {
        Note "התמלול לא רץ ($($done.Count)/$($audio.Count) מתוקנים) — מפעיל אותו שוב"
        Start-Process -FilePath $py -ArgumentList "scripts\transcribe_folder_max.py --dir benchmark_private\halacha-train --recursive --half-price" `
            -RedirectStandardOutput (Join-Path $root "logs\halacha-transcribe-chain.log") -WindowStyle Hidden -WorkingDirectory $root
    }
    Start-Sleep 120
}
Note "כל $($audio.Count) השיעורים תומללו ותוקנו"

& $py scripts\build_halacha_clips.py --lessons benchmark_private\halacha-train benchmark_private\rav-moshe-shapira --out $Clips *>> $log
& $py scripts\merge_training_sets.py --out $Merged $Gemara $Clips *>> $log
if (-not (Test-Path (Join-Path $Merged "train.jsonl"))) { Note "האיחוד נכשל — האימון לא התחיל"; exit 1 }

$waited = 0
while (((Get-PSDrive C).Free / 1GB) -lt $MinFreeGB) {
    if ($waited % 30 -eq 0) { Note ("ממתין למקום בכונן ג': {0:N1} גיגה פנויים, צריך {1}. הפעלה מחדש של המחשב מכווצת את קובץ הזיכרון הזמני." -f ((Get-PSDrive C).Free / 1GB), $MinFreeGB) }
    Start-Sleep 60; $waited++
}
Note ("מתחיל אימון ({0:N1} גיגה פנויים)" -f ((Get-PSDrive C).Free / 1GB))
& $py -I scripts\night_train.py --until $Until --save-memory --min-gpu-free-mb 3300 --gpu-fraction 0.42 `
    --min-ram-gb 4 --min-disk-gb 6 --wait-minutes 240 --data-dir $Merged --job-name $JobName *>> (Join-Path $root "logs\night-train-$JobName.log")
Note "האימון הסתיים (קוד $LASTEXITCODE)"
