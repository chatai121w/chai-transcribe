# ===========================================
#  שומר שרת האתר (פתח 8080)
# ===========================================
#  נכתב 04.12.2026. הכתובת המאובטחת ברשת הפרטית (https://yt.taild6ea03.ts.net) מעבירה הכול
#  לשרת האתר שבפתח 8080, ומשם לשרת התמלול. עד היום שרת האתר הופעל רק מתוך אפליקציית קלוד,
#  ונסגר יחד איתה — ואז הטלפון ו"שמש" קיבלו 502 (זה קרה ב-04.12 בצהריים), למרות ששרת התמלול פעל.
#
#  השומר בודק כל 30 שניות שהאתר עונה. שלוש בדיקות כושלות ברצף → מפעיל את האתר מחדש, מוסתר,
#  עם פלט ליומן logs/site-server.log. הוא לא נוגע באתר שעונה — גם אם הופעל ממקום אחר
#  (למשל מתוך אפליקציית קלוד), ולכן אין שני עותקים: הפתח קבוע (strictPort).
#
#  הפעלה ישירה:      .\scripts\site-watchdog.ps1
#  התקנה כמשימה:     .\scripts\install-site-watchdog.ps1
# ===========================================

param(
    [int]$Port = 8080,
    [int]$IntervalSeconds = 30,
    [int]$FailuresBeforeStart = 3,
    # אתר שהופעל עכשיו צריך זמן לעלות לפני שבודקים אותו שוב
    [int]$StartupGraceSeconds = 60,
    [string]$LogDir = ""
)

$ErrorActionPreference = "Continue"
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $LogDir) { $LogDir = Join-Path $projectRoot "logs" }
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$logFile = Join-Path $LogDir "site-watchdog.log"
$serverOut = Join-Path $LogDir "site-server.log"
$serverErr = Join-Path $LogDir "site-server.err.log"

function Write-SiteLog([string]$message) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -Path $logFile -Value $line -Encoding utf8
}

function Test-SiteAnswers {
    try {
        $response = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -TimeoutSec 10 -UseBasicParsing
        return $response.StatusCode -lt 500
    } catch {
        return $false
    }
}

function Test-PortTaken {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $wait = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
        return $wait.AsyncWaitHandle.WaitOne(1000) -and $client.Connected
    } catch { return $false } finally { $client.Close() }
}

function Start-Site {
    $node = (Get-Command node -ErrorAction SilentlyContinue).Source
    $vite = Join-Path $projectRoot "node_modules\vite\bin\vite.js"
    if (-not $node -or -not (Test-Path $vite)) {
        Write-SiteLog "לא נמצא node או vite — אי אפשר להפעיל את האתר"
        return
    }
    Start-Process -FilePath $node -ArgumentList "`"$vite`" --port $Port --strictPort" `
        -WorkingDirectory $projectRoot -WindowStyle Hidden `
        -RedirectStandardOutput $serverOut -RedirectStandardError $serverErr | Out-Null
    Write-SiteLog "הופעל שרת האתר בפתח $Port"
}

Write-SiteLog "השומר התחיל (פתח $Port, בדיקה כל $IntervalSeconds שניות)"
$failures = 0
while ($true) {
    if (Test-SiteAnswers) {
        if ($failures -gt 0) { Write-SiteLog "האתר עונה שוב" }
        $failures = 0
    } else {
        $failures++
        if ($failures -ge $FailuresBeforeStart) {
            if (Test-PortTaken) {
                # משהו תופס את הפתח אבל לא עונה כאתר — לא מפעילים עותק שני שייכשל על פתח תפוס
                Write-SiteLog "הפתח $Port תפוס אבל האתר לא עונה — לא מפעיל עותק נוסף"
            } else {
                Start-Site
                Start-Sleep -Seconds $StartupGraceSeconds
            }
            $failures = 0
        }
    }
    Start-Sleep -Seconds $IntervalSeconds
}
