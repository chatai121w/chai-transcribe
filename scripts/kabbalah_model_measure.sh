#!/usr/bin/env bash
# מדידת מנוע הקבלה (orendar/whisper-large-v3-turbo-hebrew-kabbalah-ct2) על 11 השיעורים, דרך שרת מדידה נפרד
# (CHAI_MEASURE_MODEL — המנוע נטען למדידה בלבד ולא מופיע באתר). 07.12.2026.
# המנוע נטען ישירות מהכונן החיצוני (בלי הפניה מהמחסן הראשי — ראו הזיכרון על הכונן D).
# הוא לא ראה את מאגר הדף היומי, ולכן 11 השיעורים נקיים מולו. רק אם יעבור את השיא: שאר המבחנים.
cd "$(dirname "$0")/.."
PY=.venv/Scripts/python.exe
NAME="lora:kabbalah"
DIR="D:/huggingface-cache/hub/models--orendar--whisper-large-v3-turbo-hebrew-kabbalah-ct2/snapshots/58df162561ba7c7da15117d2a7be4bf74b24fdf5"
LOG=logs/kabbalah-model-measure.log
export PYTHONIOENCODING=utf-8 WHISPER_SERVER_URL=http://127.0.0.1:3110 CHAI_MEASURE_MODEL="$NAME=$DIR"
note() { echo "$(date '+%F %T')  $*" >> "$LOG"; }

note "התחלה: מדידת מנוע הקבלה"
$PY server/transcribe_server.py --port 3110 --no-preload >> logs/kabbalah-measure-server.log 2>&1 &
SERVER=$!
for i in $(seq 1 90); do curl -s -m 3 http://127.0.0.1:3110/health > /dev/null && break; sleep 2; done

note "11 השיעורים (נקי מול המנוע הזה)"
$PY scripts/lesson_benchmark.py --set daf-yomi --save "קבלה-מהיר" --model $NAME --compute-type int8_float16 >> "$LOG" 2>&1
kill $SERVER 2>/dev/null; taskkill //PID $SERVER //T //F > /dev/null 2>&1
note "סיום"
