#!/usr/bin/env bash
# המשך מדידת המנוע הגדול של הפורטל אחרי הכיבוי הלא צפוי של 07.12.2026 (17:36): שלושת השלבים שלא הושלמו.
# 11 השיעורים נפלו כי הכונן הראשי התמלא; המבחן הגדול נקטע בכיבוי; המדגם הגדול לא התחיל.
# שלב אחד בכל פעם, המנוע מהמחסן הראשי (לא מהכונן החיצוני).
cd "$(dirname "$0")/.."
PY=.venv/Scripts/python.exe
NAME="lora:portal-large"
DIR="$(grep '^DIR=' scripts/portal_large_measure.sh | cut -d'"' -f2)"
LOG=logs/portal-large-measure.log
export PYTHONIOENCODING=utf-8 WHISPER_SERVER_URL=http://127.0.0.1:3110 CHAI_MEASURE_MODEL="$NAME=$DIR"
note() { echo "$(date '+%F %T')  $*" >> "$LOG"; }

note "המשך אחרי הכיבוי: שלושת השלבים שנשארו"
$PY server/transcribe_server.py --port 3110 --no-preload >> logs/portal-large-measure-server.log 2>&1 &
SERVER=$!
for i in $(seq 1 90); do curl -s -m 3 http://127.0.0.1:3110/health > /dev/null && break; sleep 2; done
note "11 השיעורים (בסיכון לחפיפה) — שוב"
$PY scripts/lesson_benchmark.py --set daf-yomi --save "פורטל-גדול" --model $NAME --compute-type int8_float16 >> "$LOG" 2>&1
note "המבחן הגדול (בסיכון לחפיפה) — שוב"
$PY scripts/test24_benchmark.py --model $NAME --label "פורטל-גדול" >> "$LOG" 2>&1
kill $SERVER 2>/dev/null; taskkill //PID $SERVER //T //F > /dev/null 2>&1
note "המדגם הגדול של עברית רגילה (נקי, טעינה ישירה)"
$PY scripts/saspeech_check.py --model "$DIR" --compute-type int8_float16 --save "עברית-רגילה-גדול-פורטל-גדול" >> "$LOG" 2>&1
note "סיום"
