# ===========================================
#  Whisper server watchdog
# ===========================================
#  Keeps the local transcription server alive. It is started once and then
#  nothing supervises it, so a machine crash, a reboot or an accidental kill
#  leaves it down until someone notices — usually as an unexplained 502.
#
#  This polls /health and restarts the server whenever it stops answering.
#  Everything it does is written to logs/watchdog.log, and the server's own
#  output finally lands in logs/whisper-server.log instead of a hidden window.
#
#  Run directly:
#    .\scripts\whisper-watchdog.ps1
#  Install as a logon task (recommended):
#    .\scripts\install-watchdog.ps1
# ===========================================

param(
    [int]$Port = 3000,
    [int]$IntervalSeconds = 30,
    [string]$Model = "ivrit-ai/whisper-large-v3-turbo-ct2",
    # Give a starting server time to load its model before judging it dead.
    [int]$StartupGraceSeconds = 180,
    # כמה בדיקות כושלות ברצף נדרשות לפני שהורגים שרת שהתהליך שלו חי.
    #
    # עד 29.11.2026 בדיקה אחת שלא נענתה תוך 5 שניות הספיקה, והשרת נהרג מיד —
    # גם באמצע תמלול. כשהמחשב עמוס (תמלול כבד, בנייה שרצה במקביל) בדיקה בודדת
    # מתעכבת בקלות, והמשתמש איבד עבודה: זה קרה ב-27.11, פעמיים ב-28.11 וב-29.11.
    # שרת שעסוק אינו שרת תקוע. רק שתיקה רצופה של כדקה וחצי נחשבת תקיעה.
    [int]$FailuresBeforeRestart = 3,
    # כמה זמן לחכות לתשובה של בדיקת התקינות
    [int]$HealthTimeoutSeconds = 10,
    # האם לטעון את המנוע לכרטיס המסך כבר בהפעלה.
    #
    # ברירת המחדל היא לא, והסיבה מעשית: המשימה הזאת רצה בכל כניסה
    # למחשב, וטעינה מוקדמת תופסת כשלושה ג'יגה-בייט בכרטיס המסך גם
    # כשלא מתמללים כלום — ואז שום תוכנית אחרת לא יכולה להשתמש בהם.
    #
    # זה לא מאט את העבודה: האתר טוען את המנוע בעצמו, במקביל להעלאת
    # הקובץ, ולכן שלוש-עשרה שניות הטעינה מתרחשות בזמן שההעלאה רצה
    # ממילא. המנוע גם משתחרר מעצמו אחרי עשר דקות בלי שימוש, ולכן
    # טעינה מוקדמת רק מקדימה את התפיסה — היא אינה מונעת את השחרור.
    [switch]$PreloadModel,
    # לבדיקות בלבד (scripts/test_watchdog_stuck_server.py): שרת חלופי, טווח שערים
    # ותיקיית יומנים נפרדים, כדי שבדיקה של השומר לא תיגע בשרת האמיתי וביומנים שלו.
    [string]$ServerScript = "",
    [int]$ScanFrom = 3000,
    [int]$ScanTo = 3019,
    [string]$LogDir = ""
)

$ErrorActionPreference = "Continue"
$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "port-utils.ps1")
$logDir      = if ($LogDir) { $LogDir } else { Join-Path $projectRoot "logs" }
$watchdogLog = Join-Path $logDir "watchdog.log"
$serverLog   = Join-Path $logDir "whisper-server.log"
$serverErr   = Join-Path $logDir "whisper-server.err.log"
$portState   = Join-Path $logDir "whisper-port.json"

if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }

function Write-WatchdogLog {
    param([string]$Message, [string]$Level = "INFO")
    $line = "{0} [{1}] {2}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Level, $Message
    Add-Content -Path $watchdogLog -Value $line -Encoding UTF8
    Write-Host $line
}

function Get-PythonExe {
    foreach ($candidate in @("venv-whisper\Scripts\python.exe", ".venv\Scripts\python.exe")) {
        $full = Join-Path $projectRoot $candidate
        if (Test-Path $full) { return $full }
    }
    return $null
}

function Test-ServerHealthy {
    try {
        $r = Invoke-RestMethod -Uri "http://localhost:$Port/health" -TimeoutSec $HealthTimeoutSeconds -ErrorAction Stop
        return $r.status -eq "ok"
    } catch {
        return $false
    }
}

function Find-RunningWhisperPort {
    foreach ($candidate in $ScanFrom..$ScanTo) {
        try {
            $r = Invoke-RestMethod -Uri "http://127.0.0.1:$candidate/health" -TimeoutSec 1 -ErrorAction Stop
            if ($r.status -eq "ok") { return $candidate }
        } catch { }
    }
    return $null
}

function Save-SelectedPort {
    @{ port = $Port; updatedAt = (Get-Date).ToUniversalTime().ToString('o') } |
        ConvertTo-Json | Set-Content -LiteralPath $portState -Encoding UTF8
}

function Resolve-WhisperPort {
    $runningPort = Find-RunningWhisperPort
    if ($null -ne $runningPort) {
        $script:Port = [int]$runningPort
    } elseif (-not (Test-LocalPortAvailable -Port $Port)) {
        $oldPort = $Port
        $script:Port = Resolve-AvailablePort -PreferredPort $ScanFrom -MaxAttempts ($ScanTo - $ScanFrom + 1)
        Write-WatchdogLog "Port $oldPort is occupied by another application; switching Whisper to $Port" "WARN"
    }
    Save-SelectedPort
}

function Get-ServerProcess {
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*transcribe_server*" -and $_.CommandLine -like "*--port $Port*" }
}

# עותקים של השרת שהשומר הזה הפעיל ועדיין חיים.
#
# ב-29.11.2026 הדיסק החיצוני הפסיק להגיב, והשרת נתקע בהפעלה כשניסה לקרוא ממנו.
# השומר ראה שהשער תפוס, הסיק ש"תוכנה אחרת" תופסת אותו, ועבר לשער הבא — כל שלוש
# וחצי דקות, 16 פעמים, עד שהמחשב נחנק. העותקים התקועים גם לא נסגרו בפקודה.
# הכלל מעכשיו: כל עוד עותק שהפעלנו עדיין חי, לא מפעילים עותק נוסף, ולא משנה
# מה מצב השער. הבדיקה היא לפי מספר התהליך, כי שאילתה על כל התהליכים במחשב
# נתקעת בעצמה כשהמחשב עמוס.
$script:startedPids = @()

function Get-LiveStartedCopies {
    $script:startedPids = @($script:startedPids | Where-Object {
        $null -ne (Get-Process -Id $_ -ErrorAction SilentlyContinue)
    })
    return $script:startedPids.Count
}

$script:lastStuckNotice = [datetime]::MinValue
function Write-StuckNotice {
    param([string]$Message)
    # פעם בעשר דקות, כדי שהיומן לא יתמלא באותה שורה
    if (((Get-Date) - $script:lastStuckNotice).TotalMinutes -ge 10) {
        Write-WatchdogLog $Message "ERROR"
        $script:lastStuckNotice = Get-Date
    }
}

function Start-WhisperServer {
    $python = Get-PythonExe
    if (-not $python) {
        Write-WatchdogLog "No Python venv found — cannot start the server. Run scripts\setup-venv.ps1" "ERROR"
        return $false
    }
    $script = if ($ServerScript) { $ServerScript } else { Join-Path $projectRoot "server\transcribe_server.py" }
    if (-not (Test-Path $script)) {
        Write-WatchdogLog "Server script missing at $script" "ERROR"
        return $false
    }

    # Roll the log so a restart loop cannot fill the disk.
    foreach ($f in @($serverLog, $serverErr)) {
        if ((Test-Path $f) -and ((Get-Item $f).Length -gt 20MB)) {
            Move-Item $f "$f.1" -Force -ErrorAction SilentlyContinue
        }
    }

    $preloadArg = if ($PreloadModel) { "" } else { " --no-preload" }
    Write-WatchdogLog "Starting server on port $Port (model: $Model, preload: $($PreloadModel.IsPresent))"
    $started = Start-Process -FilePath $python `
        -ArgumentList "`"$script`" --port $Port --model `"$Model`"$preloadArg" `
        -WorkingDirectory $projectRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput $serverLog `
        -RedirectStandardError $serverErr `
        -PassThru
    if ($started) { $script:startedPids += $started.Id }
    return $true
}

Resolve-WhisperPort
Write-WatchdogLog "Watchdog started — checking port $Port every ${IntervalSeconds}s"

$startedAt = $null
$failedChecks = 0
while ($true) {
    $runningElsewhere = Find-RunningWhisperPort
    if ($null -ne $runningElsewhere -and $runningElsewhere -ne $Port) {
        $script:Port = [int]$runningElsewhere
        Save-SelectedPort
        Write-WatchdogLog "Discovered Whisper on port $Port"
    }
    if (Test-ServerHealthy) {
        if ($null -ne $startedAt) {
            Write-WatchdogLog "Server is healthy again"
            $startedAt = $null
        } elseif ($failedChecks -gt 0) {
            Write-WatchdogLog "Server answered again after $failedChecks missed check(s) — it was busy, not stuck"
        }
        $failedChecks = 0
    } else {
        $failedChecks++
        $proc = Get-ServerProcess
        $liveCopies = Get-LiveStartedCopies
        if ($null -ne $startedAt -and ((Get-Date) - $startedAt).TotalSeconds -lt $StartupGraceSeconds -and ($proc -or $liveCopies -gt 0)) {
            # Still loading its model — not dead, just slow.
        } elseif ($null -ne $startedAt -and $liveCopies -gt 0) {
            # עותק שהפעלנו עדיין חי ולא עלה בזמן. מנסים לסגור אותו; עותק חדש יופעל רק
            # אחרי שהוא באמת נעלם. אם הוא לא נסגר — הוא תקוע בתוך המערכת (בדרך כלל
            # על דיסק שלא מגיב), ועותק נוסף רק יתקע גם הוא.
            $script:startedPids | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
            $proc | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
            Start-Sleep -Seconds 3
            if ((Get-LiveStartedCopies) -gt 0) {
                Write-StuckNotice "Server did not come up and its process will not close ($($script:startedPids -join ', ')) — NOT starting another copy. Usual cause: a disk that stopped responding (check the external drive)."
            } else {
                Write-WatchdogLog "Server did not come up within $StartupGraceSeconds seconds — closed it and starting again" "WARN"
                if (Start-WhisperServer) { $startedAt = Get-Date }
                $failedChecks = 0
            }
        } elseif ($proc -and $null -eq $startedAt) {
            if ($failedChecks -lt $FailuresBeforeRestart) {
                # התהליך חי ולא ענה: כנראה עסוק. לא הורגים על סמך בדיקה אחת.
                Write-WatchdogLog "Process alive but /health not answering ($failedChecks of $FailuresBeforeRestart) — waiting, it may be busy" "WARN"
            } else {
                # Process exists but has not answered for several checks in a row: it is wedged.
                Write-WatchdogLog "Process alive but /health not answering for $failedChecks checks in a row — restarting" "WARN"
                $proc | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
                Start-Sleep -Seconds 2
                if (Start-WhisperServer) { $startedAt = Get-Date }
                $failedChecks = 0
            }
        } elseif ($liveCopies -gt 0) {
            Write-StuckNotice "A server copy started earlier is still alive ($($script:startedPids -join ', ')) — NOT starting another copy."
        } else {
            if ($null -eq $startedAt) { Write-WatchdogLog "Server is down" "WARN" }
            if (-not (Test-LocalPortAvailable -Port $Port)) {
                Resolve-WhisperPort
            }
            if (Start-WhisperServer) { $startedAt = Get-Date }
        }
    }
    Start-Sleep -Seconds $IntervalSeconds
}
