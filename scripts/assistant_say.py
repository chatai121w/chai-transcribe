"""
שולח תשובה של קלוד לחלון העוזר החי באתר (03.12.2026). ראה server/live_assistant.py.

    python scripts/assistant_say.py "הטקסט"            # תשובה רגילה
    python scripts/assistant_say.py --step "לוחץ על X"  # שורת צעד בהדגמה
"""
import argparse
import json
import sys
import urllib.request

SERVER = "http://127.0.0.1:3000"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("text")
    parser.add_argument("--step", action="store_true")
    args = parser.parse_args()
    body = json.dumps({"text": args.text, "step": args.step}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(f"{SERVER}/assistant/reply", data=body,
                                     headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(request, timeout=10) as response:
        row = json.loads(response.read().decode("utf-8"))
    sys.stdout.buffer.write(f"נשלח ({row.get('n')})\n".encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
