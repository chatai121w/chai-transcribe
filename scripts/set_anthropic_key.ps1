# מכניס את מפתח הגישה של ממשק קלוד לקובץ המקומי .env.anthropic.local
# ההקלדה מוסתרת, והמפתח עצמו לא מוצג ולא נכנס להיסטוריית הפקודות.
# הרצה:  & .\scripts\set_anthropic_key.ps1

$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$file = Join-Path $root '.env.anthropic.local'

Write-Host ''
Write-Host '  ===================================================='
Write-Host '   הכנסת מפתח הגישה של ממשק קלוד'
Write-Host '  ===================================================='
Write-Host ''
Write-Host '   הדבק כאן את המפתח (קליק ימני מדביק), ולחץ אנטר.'
Write-Host '   ההקלדה מוסתרת - לא יופיע כלום על המסך. זה תקין.'
Write-Host ''

$secure = Read-Host '   המפתח' -AsSecureString
$plain = [System.Net.NetworkCredential]::new('', $secure).Password
$plain = $plain.Trim()

if ($plain.Length -eq 0) {
    Write-Host ''
    Write-Host '   לא הוכנס דבר. הקובץ לא שונה.' -ForegroundColor Yellow
    Write-Host ''
    exit 1
}
if (-not $plain.StartsWith('sk-ant-')) {
    Write-Host ''
    Write-Host '   המפתח אינו נראה תקין - הוא אמור להתחיל בתווים sk-ant' -ForegroundColor Red
    Write-Host '   הקובץ לא שונה. נסה שוב.' -ForegroundColor Red
    Write-Host ''
    exit 1
}

$lines = @(
    '# מפתח הגישה לממשק קלוד - לניסוי תיקון התמלולים.',
    '# הקובץ מוסתר מהמאגר הציבורי בזכות הכלל *.local בקובץ .gitignore',
    '# אין להעתיק את המפתח לקובץ .env הרגיל, שהוא כן נמצא בתוך המאגר.',
    '',
    ('ANTHROPIC_API_KEY=' + $plain)
)
Set-Content -Path $file -Value $lines -Encoding utf8

Write-Host ''
Write-Host ('   נשמר בהצלחה. אורך המפתח: ' + $plain.Length + ' תווים.') -ForegroundColor Green
Write-Host ('   מתחיל בתווים: ' + $plain.Substring(0, 11) + '...')
Write-Host ''
Write-Host '   עכשיו חזור לשיחה ותגיד: שמרתי'
Write-Host ''
