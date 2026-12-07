#!/usr/bin/env bash
# המשך המדידות של אימון ההלכה אחרי עצירה (07.12.2026). 11 השיעורים כבר נמדדו ונרשמו ב-09:00.
# שרת מדידה נפרד על פתחה 3110, כמו ב-after_training.py, כדי לא לגעת בשרת של האתר.
cd "$(dirname "$0")/.."
JOB=night-20261207-halacha
PY=.venv/Scripts/python.exe
LOG=logs/halacha-measure-resume.log
export PYTHONIOENCODING=utf-8 WHISPER_SERVER_URL=http://127.0.0.1:3110
note() { echo "$(date '+%F %T')  $*" >> "$LOG"; }

note "התחלה: המשך המדידות של $JOB"
$PY server/transcribe_server.py --port 3110 --no-preload >> logs/halacha-measure-server.log 2>&1 &
SERVER=$!
for i in $(seq 1 90); do curl -s -m 3 http://127.0.0.1:3110/health > /dev/null && break; sleep 2; done

note "המבחן הגדול"
$PY scripts/test24_benchmark.py --model lora:$JOB --label "אימון-$JOB" >> "$LOG" 2>&1
note "עברית רגילה"
$PY scripts/server_transcribe_check.py --save "עברית-רגילה-$JOB" --field model=lora:$JOB --field compute_type=int8_float16 >> "$LOG" 2>&1
note "שער האיכות"
$PY scripts/register_measured_model.py --job $JOB --set daf-yomi --before מהיר --after "אימון-$JOB" \
    --general-before עברית-רגילה-מהיר-היום --general-after "עברית-רגילה-$JOB" --train-data daf-yomi-train \
    --label-source "portal-daf-yomi/portal-daf-yomi-whisper-dataset + תיקון קלוד להלכה" --label "מהיר + לשון הקודש + הלכה (14,369 קטעים)" >> "$LOG" 2>&1
note "שיעורים שהמנוע לא ראה"
$PY scripts/build_unseen_benchmark.py --engine server --min-clips 2 --model lora:$JOB --compute-type int8_float16 \
    --save "שרת-אימון-הלכה" >> "$LOG" 2>&1
note "שיעור ההלכה של זילברמן"
$PY scripts/relisten_rerun.py --old benchmark_private/zilberman --new benchmark_private/zilberman-0612 \
    --engine lora:$JOB "מאומן-הלכה" >> "$LOG" 2>&1
note "נתוני לוח המצב"
$PY scripts/dashboard_data.py >> "$LOG" 2>&1
kill $SERVER 2>/dev/null; taskkill //PID $SERVER //T //F > /dev/null 2>&1
note "סיום"
