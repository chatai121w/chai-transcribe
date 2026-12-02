# מפעיל ברקע את מה שהאתר אינו צריך כדי להיפתח: תוכנת המודלים המקומיים ושרת התמלול.
#
# עד 02.12.2026 כל זה רץ בתוך start-local.ps1 לפני האתר: חיפוש של 20 כתובות (שנייה לכל כתובת
# סגורה) והמתנה לשרת התמלול. כשהשרת היה כבוי עברו כ-40 שניות לפני שהאתר בכלל התחיל לעלות.
# האתר מוצא את השרת בעצמו כשהוא מוכן, ולכן אין סיבה לחכות לו.
param(
    [int]$VitePort = 8080,
    [int]$WhisperPort = 3000,
    [string]$Model = "ivrit-ai/whisper-large-v3-turbo-ct2",
    [string]$WatchdogTask = "ChaiTranscribe-WhisperWatchdog",
    # רק מדווח מה היה עושה, בלי להפעיל דבר
    [switch]$DryRun
)

$ErrorActionPreference = "Continue"
$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "port-utils.ps1")

$logDir = Join-Path $projectRoot "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$logFile = Join-Path $logDir "background-services.log"
function Write-ServiceLog([string]$Message) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $Message"
    Add-Content -Path $logFile -Value $line -Encoding utf8
    if ($DryRun) { Write-Host $line }
}

# האתר קודם: מחכים שיתחיל להאזין, ורק אז מעמיסים על המחשב
for ($i = 0; $i -lt 60 -and -not $DryRun; $i++) {
    if (Get-NetTCPConnection -State Listen -LocalPort $VitePort -ErrorAction SilentlyContinue) { break }
    Start-Sleep -Seconds 1
}

# --- תוכנת המודלים המקומיים ---
if ((Get-Command ollama -ErrorAction SilentlyContinue) -and -not (Get-Process ollama -ErrorAction SilentlyContinue)) {
    Write-ServiceLog "מפעיל את תוכנת המודלים המקומיים"
    if (-not $DryRun) {
        $env:OLLAMA_ORIGINS = "*"
        Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
    }
}

# --- שרת התמלול ---
# בודקים רק כתובות שמישהו מאזין בהן. פנייה לכתובת סגורה עולה בחלונות שנייה שלמה.
$listening = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
    Where-Object { $_.LocalPort -ge $WhisperPort -and $_.LocalPort -lt ($WhisperPort + 20) } |
    Select-Object -ExpandProperty LocalPort -Unique | Sort-Object)
foreach ($candidate in $listening) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$candidate/health" -TimeoutSec 5
        if ($health.status -eq "ok") {
            Write-ServiceLog "שרת התמלול כבר פועל בכתובת $candidate"
            exit 0
        }
    } catch { }
}

# יש שומר אוטומטי שמעלה את השרת. הפעלה נוספת מכאן הייתה יוצרת שני שרתים על אותו כרטיס מסך.
$watchdog = Get-ScheduledTask -TaskName $WatchdogTask -ErrorAction SilentlyContinue
if ($watchdog -and $watchdog.State -ne "Disabled") {
    if ($watchdog.State -eq "Running") {
        Write-ServiceLog "שרת התמלול אינו עונה עדיין; השומר האוטומטי פועל ויעלה אותו"
    } else {
        Write-ServiceLog "מפעיל את השומר האוטומטי של שרת התמלול"
        if (-not $DryRun) { Start-ScheduledTask -TaskName $WatchdogTask }
    }
    exit 0
}

$venvPython = Join-Path $projectRoot "venv-whisper\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { $venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe" }
if (-not (Test-Path $venvPython)) {
    Write-ServiceLog "סביבת שרת התמלול לא נמצאה; האתר עובד בלי תמלול מקומי"
    exit 1
}
$port = Resolve-AvailablePort -PreferredPort $WhisperPort
Write-ServiceLog "מפעיל את שרת התמלול בכתובת $port"
if (-not $DryRun) {
    Start-Process -FilePath $venvPython `
        -ArgumentList "server\transcribe_server.py --port $port --model `"$Model`"" `
        -WorkingDirectory $projectRoot -WindowStyle Minimized
}
