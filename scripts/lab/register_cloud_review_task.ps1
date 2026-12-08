# רישום הסנכרון של בדיקת התמלולים בענן כמשימה מתוזמנת של חלונות (08.12.2026).
#
# מה זה עושה: כל 10 דקות, וגם בכל כניסה למחשב, מריץ פעם אחת:
#     .venv\Scripts\pythonw.exe scripts\lab\cloud_review_sync.py once
# (משיכת תשובות מהטלפון והחלתן, ואז העלאת מקומות חדשים). בלי חלון, רק כשהמשתמש מחובר למחשב,
# ובלי לשמור סיסמה במשימה. היומן: logs\cloud-review-sync.log
#
# הסרה:   powershell -File scripts\lab\register_cloud_review_task.ps1 -Remove
param([switch]$Remove)

$ErrorActionPreference = 'Stop'
$name = 'ChaiTranscribe-CloudReviewSync'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)

if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    Write-Output "המשימה $name הוסרה"
    return
}

$py = Join-Path $root '.venv\Scripts\pythonw.exe'
$script = Join-Path $root 'scripts\lab\cloud_review_sync.py'
if (-not (Test-Path $py)) { throw "לא נמצא $py" }

$action = New-ScheduledTaskAction -Execute $py -Argument "`"$script`" once" -WorkingDirectory $root
$every = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 10)
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $name -Action $action -Trigger @($every, $logon) -Settings $settings -Principal $principal `
    -Description 'בדיקת תמלולים בענן: משיכת תשובות מהטלפון והעלאת מקומות חדשים (scripts\lab\cloud_review_sync.py)' -Force | Out-Null
Write-Output "המשימה $name נרשמה: כל 10 דקות ובכל כניסה למחשב"
