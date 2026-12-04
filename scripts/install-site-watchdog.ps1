# ===========================================
#  התקנה / הסרה של שומר שרת האתר כמשימה בכניסה למחשב
# ===========================================
#  כמו install-watchdog.ps1 של שרת התמלול: משימה מוסתרת שרצה בכל כניסה למחשב ומפעילה
#  את site-watchdog.ps1, כדי שהאתר בפתח 8080 (והכתובת המאובטחת לטלפון ול"שמש") יחזור לבד.
#
#    .\scripts\install-site-watchdog.ps1              # התקנה והפעלה מיד
#    .\scripts\install-site-watchdog.ps1 -Uninstall   # הסרה
#    .\scripts\install-site-watchdog.ps1 -Status      # מצב
# ===========================================

param(
    [switch]$Uninstall,
    [switch]$Status,
    [int]$Port = 8080
)

$ErrorActionPreference = "Stop"
$taskName    = "ChaiTranscribe-SiteWatchdog"
$projectRoot = Split-Path -Parent $PSScriptRoot
$watchdog    = Join-Path $projectRoot "scripts\site-watchdog.ps1"

function Get-Task { Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue }

if ($Status) {
    $task = Get-Task
    if ($task) {
        $info = Get-ScheduledTaskInfo -TaskName $taskName
        Write-Host "משימה: $taskName | מצב: $($task.State) | הרצה אחרונה: $($info.LastRunTime)"
    } else {
        Write-Host "השומר אינו מותקן."
    }
    try {
        Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -TimeoutSec 5 -UseBasicParsing | Out-Null
        Write-Host "האתר עונה בפתח $Port"
    } catch {
        Write-Host "האתר לא עונה בפתח $Port"
    }
    return
}

if ($Uninstall) {
    if (Get-Task) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false; Write-Host "השומר הוסר." }
    else { Write-Host "השומר לא היה מותקן." }
    return
}

if (-not (Test-Path $watchdog)) { throw "לא נמצא $watchdog" }

$shell = (Get-Command pwsh -ErrorAction SilentlyContinue)?.Source
if (-not $shell) { $shell = (Get-Command powershell).Source }

$action = New-ScheduledTaskAction -Execute $shell `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$watchdog`" -Port $Port" `
    -WorkingDirectory $projectRoot
$trigger  = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -StartWhenAvailable -MultipleInstances IgnoreNew

if (Get-Task) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false }
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings `
    -Description "שומר על שרת האתר של chai-transcribe בפתח 8080 ומפעיל אותו מחדש אם נסגר." | Out-Null
Start-ScheduledTask -TaskName $taskName

Write-Host "השומר הותקן ופועל. יומן: logs\site-watchdog.log"
