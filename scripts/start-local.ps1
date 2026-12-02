# ===========================================
#  הפעלת האתר במחשב הזה
# ===========================================
#  האתר עולה ראשון, הדפדפן נפתח כשהאתר מוכן, ושאר השירותים (שרת התמלול
#  ותוכנת המודלים המקומיים) עולים ברקע — ראה start-background-services.ps1.
#
#    .\scripts\start-local.ps1
#    .\scripts\start-local.ps1 -VitePort 8090
# ===========================================

param(
    [int]$VitePort = 8080,
    [int]$WhisperPort = 3000,
    [string]$Model = "ivrit-ai/whisper-large-v3-turbo-ct2"
)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "port-utils.ps1")

function Start-BackgroundServices([int]$SitePort) {
    $services = Join-Path $PSScriptRoot "start-background-services.ps1"
    Start-Process -FilePath (Get-Process -Id $PID).Path -WindowStyle Hidden -ArgumentList @(
        "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$services`"",
        "-VitePort", $SitePort, "-WhisperPort", $WhisperPort, "-Model", "`"$Model`""
    )
}

# האתר כבר פועל: פותחים אותו, ולא מעלים עותק שני בכתובת אחרת (שם אין התחברות שמורה).
if (Get-NetTCPConnection -State Listen -LocalPort $VitePort -ErrorAction SilentlyContinue) {
    $alreadyOurs = $false
    try {
        $page = Invoke-WebRequest -Uri "http://localhost:$VitePort/" -TimeoutSec 10 -UseBasicParsing
        $alreadyOurs = $page.Content -match "Smart Hebrew Transcriber"
    } catch { }
    if ($alreadyOurs) {
        Write-Host "האתר כבר פועל. פותח אותו בדפדפן." -ForegroundColor Green
        Start-BackgroundServices $VitePort
        if ($env:BROWSER -ne "none") { Start-Process "http://localhost:$VitePort" }
        exit 0
    }
}

$requestedVitePort = $VitePort
$VitePort = Resolve-AvailablePort -PreferredPort $requestedVitePort
if ($VitePort -ne $requestedVitePort) {
    Write-Host "כתובת $requestedVitePort תפוסה; האתר יעלה בכתובת $VitePort." -ForegroundColor Yellow
}

Push-Location $projectRoot
try {
    if (-not (Test-Path "node_modules")) {
        Write-Host "מתקין את חבילות האתר (פעם ראשונה בלבד)..." -ForegroundColor Yellow
        npm install --silent 2>$null
    }

    Start-BackgroundServices $VitePort

    Write-Host "האתר עולה: http://localhost:$VitePort" -ForegroundColor Green
    Write-Host "שרת התמלול עולה ברקע. הדפדפן ייפתח לבד כשהאתר מוכן." -ForegroundColor Green
    Write-Host "לעצירת האתר: לסגור את החלון הזה." -ForegroundColor Gray

    # הדפדפן נפתח על ידי שרת האתר, אחרי שהוא מאזין. קודם הוא נפתח לפניו והציג שגיאה.
    npm run dev:vite -- --host 127.0.0.1 --port $VitePort --strictPort --open "http://localhost:$VitePort/"
} finally {
    Pop-Location
}
