# -*- coding: utf-8 -*-
"""מסמן מנוע שאומן כמנוע המומלץ במחשב הזה. האתר יבחר בו מראש במקום ברירת המחדל.

הסימון נשמר ברשימת המנועים של המחשב (server/lora_runs/trained_models.json), שאינה
במאגר: מנוע שאומן קיים רק כאן, ולכן גם ההמלצה. מנוע אחד בלבד מסומן בכל רגע.
מנוע שלא עבר את שער האיכות אינו מסומן.

    python scripts/recommend_model.py lora:night-20261201-1215
    python scripts/recommend_model.py --none        # לבטל, ולחזור לברירת המחדל הרגילה
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "server"))


def mark(models: list[dict], model_id: str | None, gate) -> list[dict]:
    """מחזיר את הרשימה עם המלצה אחת לכל היותר. זורק אם המנוע לא קיים או לא עבר את השער."""
    if model_id is not None:
        entry = next((m for m in models if m.get("model_id") == model_id), None)
        if entry is None:
            raise ValueError(f"אין מנוע בשם {model_id} ברשימה")
        passed, reasons = gate(entry)
        if not passed:
            raise ValueError(f"המנוע לא עבר את שער האיכות: {'; '.join(reasons)}")
    out = []
    for model in models:
        model = {key: value for key, value in model.items() if key != "recommended"}
        if model.get("model_id") == model_id:
            model["recommended"] = True
        out.append(model)
    return out


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("model", nargs="?")
    parser.add_argument("--none", action="store_true", help="לבטל את ההמלצה")
    args = parser.parse_args()
    if not args.model and not args.none:
        parser.error("צריך שם מנוע, או --none")
    from training_routes import TRAINED_MODELS_FILE, _model_quality_gate
    models = json.loads(TRAINED_MODELS_FILE.read_text(encoding="utf-8"))
    try:
        models = mark(models, None if args.none else args.model, _model_quality_gate)
    except ValueError as err:
        print(err)
        return 2
    temporary = TRAINED_MODELS_FILE.with_name(TRAINED_MODELS_FILE.name + ".tmp")   # נפילה באמצע לא תמחק את הרשימה
    temporary.write_text(json.dumps(models, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, TRAINED_MODELS_FILE)
    print("ההמלצה בוטלה" if args.none else f"{args.model} מסומן כמומלץ במחשב הזה")
    return 0


if __name__ == "__main__":
    sys.exit(main())
