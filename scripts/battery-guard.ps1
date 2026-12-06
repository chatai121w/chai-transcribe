# ===========================================
#  שומר הסוללה (06.12.2026)
# ===========================================
#  למה: עם המטען הנוכחי המחשב חונק את כרטיס המסך ל-5.5 ואט (כ-750 מגה-הרץ).
#  בלי מטען — כרטיס המסך מקבל 25–60 ואט (עד 2,950 מגה-הרץ), והסוללה מתרוקנת בכ-46 ואט.
#  לכן עובדים מהסוללה עד שהיא יורדת, ואז השומר מוודא שהמחשב לא לוקח יותר ממה שהוא מקבל:
#
#   - ב-AlertPercent (55%) בלי מטען: התראה "חבר את המטען" (פעם אחת לכל ירידה).
#   - ב-PausePercent (50%) ומטה, כשהסוללה מתרוקנת בקצב של יותר מ-MaxDrainWatts:
#     משהה את שרשרת הלילה (המבחן / האימון) ואת כל התהליכים שהיא הפעילה.
#     את שרת התמלול עצמו לא משהים — השומר שלו היה הורג אותו כ"תקוע".
#   - ממשיך כשהסוללה חזרה ל-ResumePercent (55%). ההשהיה נרשמת בקובץ, ושומר שמופעל מחדש
#     מפעיל בחזרה כל מה שהשומר הקודם השהה.
#
#  יומן: logs\battery-guard.log
#    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\battery-guard.ps1
# ===========================================
param(
    [int]$AlertPercent = 55,
    [int]$PausePercent = 50,
    [int]$ResumePercent = 55,
    [int]$FullPercent = 97,
    [double]$MaxDrainWatts = 3,
    [int]$IntervalSeconds = 20,
    [string]$ChainPattern = "night_chain\.ps1|test24_benchmark\.py|night_train\.py|after_training\.py",
    [double]$DiskAlertGB = 4,
    [double]$DiskPauseGB = 2.5,
    [double]$DiskResumeGB = 5,
    [switch]$Once
)
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$log = Join-Path $root "logs\battery-guard.log"
$beat = Join-Path $root "logs\battery-guard.beat.txt"
function Note([string]$text) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $text
    # תוכנית מעקב שקוראת את היומן (tail -F) נועלת אותו לרגעים — כך אבדו שורות ב-06.12. מנסים שוב.
    for ($i = 0; $i -lt 10; $i++) {
        try { Add-Content -Path $log -Value $line -Encoding utf8 -ErrorAction Stop; break } catch { Start-Sleep -Milliseconds 300 }
    }
    Write-Host $line
}

Add-Type -Namespace Guard -Name Native -MemberDefinition @"
[DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr h);
[DllImport("ntdll.dll")] public static extern int NtResumeProcess(IntPtr h);
[DllImport("kernel32.dll")] public static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
[DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr h);
"@

function Show-Toast([string]$title, [string]$body) {
    try {
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        $xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
        $texts = $xml.GetElementsByTagName("text")
        $texts.Item(0).AppendChild($xml.CreateTextNode($title)) | Out-Null
        $texts.Item(1).AppendChild($xml.CreateTextNode($body)) | Out-Null
        $app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
    } catch { Note "התראה לא הוצגה: $($_.Exception.Message)" }
    try { [console]::beep(880, 400); [console]::beep(660, 400) } catch {}
}

function Get-ChainTree {
    $all = Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId, CommandLine, Name
    # לעולם לא להשהות את השומר עצמו ואת מי שהפעיל אותו (בבדיקה ב-06.12 חלון הפקודות שהפעיל
    # את השומר הכיל את מילת החיפוש — והשומר השהה את עצמו). רק תהליכי פייתון / חלון פקודות
    # שמריצים את הסקריפטים עצמם.
    $mine = New-Object System.Collections.Generic.HashSet[int]
    $cur = $PID
    while ($cur -and $mine.Add([int]$cur)) { $cur = ($all | Where-Object { $_.ProcessId -eq $cur }).ParentProcessId }
    $roots = $all | Where-Object {
        # רק תהליך שמריץ את הסקריפט עצמו כקובץ (scripts\<שם>), לא פקודה שרק מזכירה את השם בתוכה
        # (פקודה של עוזר הקוד נתקעה כך — נמצא בסקירה, 06.12.2026), ולא בקשות השהיה/המשך של האימון
        $_.Name -match '^(python|pythonw|powershell|pwsh)\.exe$' -and
        $_.CommandLine -match ('scripts[\\/](' + $ChainPattern + ')') -and
        $_.CommandLine -notmatch ' -c |--pause|--continue|battery-guard' -and -not $mine.Contains([int]$_.ProcessId)
    }
    $ids = New-Object System.Collections.Generic.HashSet[int]
    $queue = New-Object System.Collections.Generic.Queue[int]
    foreach ($r in $roots) { if ($ids.Add([int]$r.ProcessId)) { $queue.Enqueue([int]$r.ProcessId) } }
    while ($queue.Count) {
        $p = $queue.Dequeue()
        foreach ($c in ($all | Where-Object { $_.ParentProcessId -eq $p })) {
            if ($c.Name -match '^(conhost|nvidia-smi)\.exe$' -or $mine.Contains([int]$c.ProcessId)) { continue }
            if ($ids.Add([int]$c.ProcessId)) { $queue.Enqueue([int]$c.ProcessId) }
        }
    }
    return @($ids)
}

$pausedFile = Join-Path $root "logs/battery-guard.paused.json"

function Set-Chain([bool]$suspend) {
    # ההשהיה נרשמת בקובץ: אם השומר נעצר בכוח בזמן השהיה, השומר הבא מפעיל מחדש בדיוק את אותם תהליכים
    if ($suspend) { $ids = Get-ChainTree; try { ConvertTo-Json @($ids) | Set-Content -Path $pausedFile -Encoding utf8 } catch {} }
    else {
        $ids = @(Get-ChainTree)
        if (Test-Path $pausedFile) { try { $ids = @($ids) + @(Get-Content $pausedFile -Raw | ConvertFrom-Json) | Select-Object -Unique } catch {} }
    }
    foreach ($id in $ids) {
        $h = [Guard.Native]::OpenProcess(0x0800, $false, $id)   # PROCESS_SUSPEND_RESUME
        if ($h -eq [IntPtr]::Zero) { Note "לא הצלחתי לגשת לתהליך $id"; continue }
        if ($suspend) { [Guard.Native]::NtSuspendProcess($h) | Out-Null } else { [Guard.Native]::NtResumeProcess($h) | Out-Null }
        [Guard.Native]::CloseHandle($h) | Out-Null
    }
    if (-not $suspend -and (Test-Path $pausedFile)) { Remove-Item $pausedFile -Force -ErrorAction SilentlyContinue }
    return $ids
}

function Read-Battery {
    $s = Get-CimInstance -Namespace root\wmi -ClassName BatteryStatus
    $full = (Get-CimInstance -Namespace root\wmi -ClassName BatteryFullChargedCapacity).FullChargedCapacity
    [pscustomobject]@{
        Percent = [math]::Round(100.0 * $s.RemainingCapacity / $full, 1)
        Online = [bool]$s.PowerOnline
        DrainW = [math]::Round($s.DischargeRate / 1000.0, 1)
        ChargeW = [math]::Round($s.ChargeRate / 1000.0, 1)
    }
}

function Get-FreeDiskGB {
    try { return [math]::Round((Get-PSDrive -Name ($root.Substring(0, 1))).Free / 1GB, 2) } catch { return $null }
}

function Invoke-Training([string]$what) {
    # ההשהיה וההמשך של האימון עצמו: קובץ השהיה בתיקיית הריצה האחרונה, דרך night_train.py
    $py = Join-Path $root ".venv\Scripts\python.exe"
    $out = & $py -I (Join-Path $root "scripts/night_train.py") $what 2>&1 | Out-String
    return $out.Trim()
}

function Test-TrainingRunning {
    $all = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -Property CommandLine
    return [bool]($all | Where-Object { $_.CommandLine -match 'night_train\.py' -and $_.CommandLine -notmatch '--pause|--continue' })
}

$diskAlerted = $false; $diskPaused = $false
$paused = $false; $alerted = $false; $fullAlerted = $false; $lastReport = Get-Date 0
if (Test-Path $pausedFile) {
    # השומר הקודם נעצר באמצע השהיה (למשל בכוח) — מפעילים מחדש את מה שהוא השהה, כדי ששום דבר לא יישאר תקוע
    $back = Set-Chain $false
    Note "נמצאה השהיה שנשארה מהשומר הקודם — הופעלו מחדש $($back.Count) תהליכים"
}
Note "שומר הסוללה התחיל: התראה ב-$AlertPercent%, השהיה ב-$PausePercent% (פריקה מעל $MaxDrainWatts ואט), המשך ב-$ResumePercent%"
try {
    while ($true) {
        $b = Read-Battery
        $state = "{0}% · מטען {1} · פריקה {2} ואט · טעינה {3} ואט" -f $b.Percent, ($(if ($b.Online) { "מחובר" } else { "מנותק" })), $b.DrainW, $b.ChargeW

        if (-not $b.Online -and $b.Percent -le $AlertPercent -and -not $alerted) {
            Note "התראה: $state — לחבר את המטען"
            Show-Toast "חבר את המטען" ("הסוללה ב-{0}%. ב-{1}% העבודה הכבדה תיעצר." -f $b.Percent, $PausePercent)
            $alerted = $true
        }
        if ($b.Online -or $b.Percent -gt $AlertPercent + 3) { $alerted = $false }

        # מחזור: הסוללה מלאה והמטען מחובר — אפשר לנתק ולחזור למלוא העוצמה (כרטיס המסך נחנק כשהמטען מחובר)
        if ($b.Online -and $b.Percent -ge $FullPercent -and -not $fullAlerted) {
            Note "מלאה: $state — אפשר לנתק את המטען"
            Show-Toast "אפשר לנתק את המטען" ("הסוללה ב-{0}%. בלי המטען כרטיס המסך עובד במלוא העוצמה." -f $b.Percent)
            $fullAlerted = $true
        }
        if (-not $b.Online) { $fullAlerted = $false }

        if (-not $paused -and $b.Percent -le $PausePercent -and $b.DrainW -gt $MaxDrainWatts) {
            $ids = Set-Chain $true
            $paused = $true
            Note "השהיה: $state — הושהו $($ids.Count) תהליכים ($($ids -join ', '))"
            Show-Toast "העבודה הכבדה הושהתה" ("הסוללה ב-{0}%. חבר את המטען; ההמשך אוטומטי." -f $b.Percent)
        }
        # המשך רק כשהסוללה חזרה ל-ResumePercent. בעבר גם "מטען מחובר והפריקה ירדה" — אבל הפריקה יורדת
        # בגלל ההשהיה עצמה, וכך העבודה נעצרה והמשיכה לסירוגין כל הלילה עם צפצוף (נמצא בסקירה, 06.12.2026)
        elseif ($paused -and $b.Percent -ge $ResumePercent) {
            $ids = Set-Chain $false
            $paused = $false
            Note "המשך: $state — הופעלו מחדש $($ids.Count) תהליכים"
        }

        $freeGB = Get-FreeDiskGB
        if ($null -ne $freeGB) {
            if ($freeGB -lt $DiskAlertGB -and -not $diskAlerted) {
                Note "כונן: נשארו $freeGB גיגה — מתקרב לסוף"
                Show-Toast "הכונן הראשי כמעט מלא" ("נשארו {0} גיגה. ב-{1} גיגה האימון יושהה וישמור את מקומו." -f $freeGB, $DiskPauseGB)
                $diskAlerted = $true
            }
            if ($freeGB -gt $DiskAlertGB + 1) { $diskAlerted = $false }
            if ($freeGB -lt $DiskPauseGB -and -not $diskPaused -and (Test-TrainingRunning)) {
                $said = Invoke-Training "--pause"
                $diskPaused = $true
                Note "כונן: נשארו $freeGB גיגה — האימון הושהה ושמר את מקומו. $said"
                Show-Toast "האימון הושהה — אין מקום בכונן" ("נשארו {0} גיגה. המקום נשמר; כשיתפנה מקום הוא ימשיך לבד." -f $freeGB)
            }
            elseif ($diskPaused -and $freeGB -ge $DiskResumeGB) {
                $said = Invoke-Training "--continue"
                $diskPaused = $false
                Note "כונן: התפנה מקום ($freeGB גיגה) — האימון ממשיך מאותה נקודה. $said"
            }
        }
        $state += " · כונן $freeGB גיגה"

        # דופק: מתעדכן בכל בדיקה — כך רואים שהשומר באמת עובד ולא רק "חי"
        try { Set-Content -Path $beat -Value ("{0}  {1}{2}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $state, $(if ($paused) { ' · מושהה' })) -Encoding utf8 } catch {}
        if (((Get-Date) - $lastReport).TotalMinutes -ge 10) { Note "מצב: $state$(if ($paused) { ' · מושהה' })"; $lastReport = Get-Date }
        if ($Once) { break }
        Start-Sleep -Seconds $IntervalSeconds
    }
}
finally {
    if ($paused) { Set-Chain $false | Out-Null; Note "השומר נעצר — שרשרת הלילה הופעלה מחדש כדי שלא תישאר מושהית" }
}
