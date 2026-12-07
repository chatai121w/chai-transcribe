#!/usr/bin/env bash
# מדידת מנוע פורטל הדף היומי (portal-daf-yomi/whisper-large-v3-ct2 (המנוע הגדול)) בכל המבחנים, דרך שרת מדידה נפרד
# (CHAI_MEASURE_MODEL — המנוע נטען למדידה בלבד ולא מופיע באתר). 07.12.2026.
# אזהרה: אין גישה למאגר האימון שלו — 11 השיעורים, המבחן הגדול ו-27 השיעורים שלא נראו עלולים להיות חלק מהאימון
# שלו. נקיים בוודאות: זילברמן (הלכה) ושני מבחני העברית הרגילה.
cd "$(dirname "$0")/.."
PY=.venv/Scripts/python.exe
NAME="lora:portal-large"
DIR="C:/Users/jj121/.cache/huggingface/hub/models--portal-daf-yomi--whisper-large-v3-ct2/snapshots/7c17d49a250b97a3a1093d473bfa394fedcc4fd9"
LOG=logs/portal-large-measure.log
export PYTHONIOENCODING=utf-8 WHISPER_SERVER_URL=http://127.0.0.1:3110 CHAI_MEASURE_MODEL="$NAME=$DIR"
note() { echo "$(date '+%F %T')  $*" >> "$LOG"; }

note "התחלה: מדידת המנוע הגדול של הפורטל"
$PY server/transcribe_server.py --port 3110 --no-preload >> logs/portal-large-measure-server.log 2>&1 &
SERVER=$!
for i in $(seq 1 90); do curl -s -m 3 http://127.0.0.1:3110/health > /dev/null && break; sleep 2; done

note "שיעור ההלכה של זילברמן (נקי)"
$PY scripts/relisten_rerun.py --old benchmark_private/zilberman --new benchmark_private/zilberman-0612 --engine "$NAME" "פורטל-גדול" >> "$LOG" 2>&1
note "30 הקטעים של עברית רגילה (נקי)"
$PY scripts/server_transcribe_check.py --save "עברית-רגילה-פורטל-גדול" --field model=$NAME --field compute_type=int8_float16 >> "$LOG" 2>&1
note "11 השיעורים (בסיכון לחפיפה)"
$PY scripts/lesson_benchmark.py --set daf-yomi --save "פורטל-גדול" --model $NAME --compute-type int8_float16 >> "$LOG" 2>&1
note "27 השיעורים שלא נראו (בסיכון לחפיפה)"
$PY scripts/build_unseen_benchmark.py --engine server --min-clips 2 --model $NAME --compute-type int8_float16 --save "שרת-פורטל-גדול" >> "$LOG" 2>&1
note "המבחן הגדול (בסיכון לחפיפה)"
$PY scripts/test24_benchmark.py --model $NAME --label "פורטל-גדול" >> "$LOG" 2>&1
kill $SERVER 2>/dev/null; taskkill //PID $SERVER //T //F > /dev/null 2>&1
note "המדגם הגדול של עברית רגילה (נקי, טעינה ישירה)"
$PY scripts/saspeech_check.py --model "$DIR" --compute-type int8_float16 --save "עברית-רגילה-גדול-פורטל-גדול" >> "$LOG" 2>&1
note "סיום"
