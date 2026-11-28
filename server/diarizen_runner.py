# -*- coding: utf-8 -*-
"""מריץ את מנוע זיהוי הדוברים DiariZen על קובץ קול אחד, וכותב את התוצאה לקובץ.

הקובץ הזה אינו רץ בתוך השרת. הוא רץ בסביבה נפרדת (‎.venv-diarizen), כי המנוע
דורש גרסאות ישנות יותר של אותן ספריות שהשרת משתמש בהן. השרת מפעיל אותו
כתוכנית נפרדת — ראה diarizen_bridge.py.

שתי הגנות שנלמדו בדרך הקשה (28.11.2026 — המחשב נתקע והופעל מחדש):

  1. מנה קטנה. ברירת המחדל של המנוע היא 32 קטעים של 16 שניות בבת אחת, וזה
     חורג מכרטיס מסך של 8 גיגה.
  2. תקרת זיכרון קשיחה. בלעדיה חריגה אינה נכשלת: היא גולשת לזיכרון המחשב,
     וחלונות נתקע. עם התקרה, חריגה מסתיימת בהודעת שגיאה רגילה.

שימוש:
    python diarizen_runner.py --audio in.wav --out out.json [--num-speakers N]
"""
import argparse
import json
import sys
import time

DEFAULT_MODEL = "BUT-FIT/diarizen-wavlm-large-s80-md-v2"


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--memory-fraction", type=float, default=0.6)
    parser.add_argument("--num-speakers", type=int, default=0)
    parser.add_argument("--min-speakers", type=int, default=0)
    parser.add_argument("--max-speakers", type=int, default=0)
    args = parser.parse_args(argv)

    import torch

    # קבצי מודל ישנים מכילים סוגי נתונים שמנוע החישוב החדש אינו טוען כברירת
    # מחדל. מאשרים במפורש רק את הסוגים שהמודל הזה צריך — לא מבטלים את ההגנה.
    safe = [torch.torch_version.TorchVersion]
    try:
        from pyannote.audio.core.task import Specifications, Problem, Resolution
        safe += [Specifications, Problem, Resolution]
    except Exception:
        pass
    torch.serialization.add_safe_globals(safe)

    on_gpu = torch.cuda.is_available()
    if on_gpu:
        torch.cuda.set_per_process_memory_fraction(max(0.1, min(0.95, args.memory_fraction)))

    from pathlib import Path
    import toml
    from huggingface_hub import snapshot_download, hf_hub_download
    from diarizen.pipelines.inference import DiariZenPipeline

    # קודם מהמחשב, בלי רשת; רק אם המודל חסר — מורידים אותו
    try:
        hub = snapshot_download(repo_id=args.model, local_files_only=True)
    except Exception:
        hub = snapshot_download(repo_id=args.model)
    try:
        embedding = hf_hub_download(repo_id="pyannote/wespeaker-voxceleb-resnet34-LM",
                                    filename="pytorch_model.bin", local_files_only=True)
    except Exception:
        embedding = hf_hub_download(repo_id="pyannote/wespeaker-voxceleb-resnet34-LM",
                                    filename="pytorch_model.bin")

    hub = Path(hub).expanduser().absolute()
    config = toml.load((hub / "config.toml").as_posix())
    config["inference"]["args"]["batch_size"] = max(1, args.batch_size)
    if args.num_speakers > 0:
        config["clustering"]["args"]["min_speakers"] = args.num_speakers
        config["clustering"]["args"]["max_speakers"] = args.num_speakers
    else:
        if args.min_speakers > 0:
            config["clustering"]["args"]["min_speakers"] = args.min_speakers
        if args.max_speakers > 0:
            config["clustering"]["args"]["max_speakers"] = args.max_speakers

    started = time.time()
    pipeline = DiariZenPipeline(
        diarizen_hub=hub,
        embedding_model=embedding,
        config_parse={"inference": config["inference"], "clustering": config["clustering"]},
    )
    result = pipeline(args.audio)

    turns = []
    for turn, _, speaker in result.itertracks(yield_label=True):
        label = f"SPEAKER_{int(speaker):02d}" if str(speaker).isdigit() else str(speaker)
        turns.append({"speaker": label, "start": round(float(turn.start), 3), "end": round(float(turn.end), 3)})
    turns.sort(key=lambda t: (t["start"], t["end"]))

    payload = {
        "engine": "diarizen",
        "model": args.model,
        "seconds": round(time.time() - started, 1),
        "device": "cuda" if on_gpu else "cpu",
        "peak_gpu_mb": round(torch.cuda.max_memory_allocated() / 1e6) if on_gpu else 0,
        "speakers": sorted({t["speaker"] for t in turns}),
        "turns": turns,
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
    print(f"DIARIZEN_OK turns={len(turns)} speakers={len(payload['speakers'])} "
          f"seconds={payload['seconds']} peak_gpu_mb={payload['peak_gpu_mb']}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # ההודעה חוזרת לשרת דרך הפלט
        print(f"DIARIZEN_ERROR {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        sys.exit(1)
