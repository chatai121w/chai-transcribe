# -*- coding: utf-8 -*-
"""מריץ את מנוע זיהוי הדוברים DiariZen, וכותב את התוצאה לקובץ.

הקובץ הזה אינו רץ בתוך השרת. הוא רץ בסביבה נפרדת (‎.venv-diarizen), כי המנוע
דורש גרסאות ישנות יותר של אותן ספריות שהשרת משתמש בהן. השרת מפעיל אותו
כתוכנית נפרדת — ראה diarizen_bridge.py.

שתי הגנות שנלמדו בדרך הקשה (28.11.2026 — המחשב נתקע והופעל מחדש):

  1. מנה קטנה. ברירת המחדל של המנוע היא 32 קטעים של 16 שניות בבת אחת, וזה
     חורג מכרטיס מסך של 8 גיגה.
  2. תקרת זיכרון קשיחה. בלעדיה חריגה אינה נכשלת: היא גולשת לזיכרון המחשב,
     וחלונות נתקע. עם התקרה, חריגה מסתיימת בהודעת שגיאה רגילה.

שני מצבי עבודה:

  • הרצה אחת:  python diarizen_runner.py --audio in.wav --out out.json
  • מצב המתנה: python diarizen_runner.py --serve
    התוכנית נשארת פעילה ומקבלת בקשות, שורה אחרי שורה. נמדד (28.11.2026):
    עצם טעינת הספריות לוקחת כ-40 שניות, והזיהוי עצמו של דקה וחצי — כ-14.
    במצב המתנה משלמים על הטעינה פעם אחת, ולא בכל הקלטה מחדש.
"""
import argparse
import json
import sys
import time

DEFAULT_MODEL = "BUT-FIT/diarizen-wavlm-large-s80-md-v2"


class Runtime:
    """הספריות והמודל, טעונים פעם אחת."""

    def __init__(self, model, batch_size, memory_fraction, segmentation_step=0.0):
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

        self.torch = torch
        self.on_gpu = torch.cuda.is_available()
        if self.on_gpu:
            torch.cuda.set_per_process_memory_fraction(max(0.1, min(0.95, memory_fraction)))

        from pathlib import Path
        import toml
        from huggingface_hub import snapshot_download, hf_hub_download
        from diarizen.pipelines.inference import DiariZenPipeline

        # קודם מהמחשב, בלי רשת; רק אם המודל חסר — מורידים אותו
        try:
            hub = snapshot_download(repo_id=model, local_files_only=True)
        except Exception:
            hub = snapshot_download(repo_id=model)
        try:
            embedding = hf_hub_download(repo_id="pyannote/wespeaker-voxceleb-resnet34-LM",
                                        filename="pytorch_model.bin", local_files_only=True)
        except Exception:
            embedding = hf_hub_download(repo_id="pyannote/wespeaker-voxceleb-resnet34-LM",
                                        filename="pytorch_model.bin")

        self.model = model
        self.hub = Path(hub).expanduser().absolute()
        self.embedding = embedding
        self.config = toml.load((self.hub / "config.toml").as_posix())
        self.config["inference"]["args"]["batch_size"] = max(1, batch_size)
        if segmentation_step and 0.05 <= segmentation_step <= 0.5:
            self.config["inference"]["args"]["segmentation_step"] = float(segmentation_step)
        self.default_clustering = dict(self.config["clustering"]["args"])
        self.default_step = self.config["inference"]["args"].get("segmentation_step", 0.1)
        self.pipeline_class = DiariZenPipeline
        self._pipeline = None
        self._pipeline_key = None

    def _pipeline_for(self, num_speakers, min_speakers, max_speakers, segmentation_step=0.0):
        """בונה את המנוע פעם אחת לכל צירוף של הגדרות, ושומר את האחרון."""
        step = float(segmentation_step) if segmentation_step and 0.05 <= float(segmentation_step) <= 0.5 \
            else self.default_step
        key = (num_speakers, min_speakers, max_speakers, step)
        if self._pipeline is not None and self._pipeline_key == key:
            return self._pipeline
        clustering = dict(self.default_clustering)
        if num_speakers > 0:
            clustering["min_speakers"] = num_speakers
            clustering["max_speakers"] = num_speakers
        else:
            if min_speakers > 0:
                clustering["min_speakers"] = min_speakers
            if max_speakers > 0:
                clustering["max_speakers"] = max_speakers
        self.config["clustering"]["args"] = clustering
        self.config["inference"]["args"]["segmentation_step"] = step
        self._pipeline = None  # משחררים את הקודם לפני שבונים חדש
        self._pipeline = self.pipeline_class(
            diarizen_hub=self.hub,
            embedding_model=self.embedding,
            config_parse={"inference": self.config["inference"], "clustering": self.config["clustering"]},
        )
        self._pipeline_key = key
        return self._pipeline

    def diarize(self, audio, num_speakers=0, min_speakers=0, max_speakers=0, segmentation_step=0.0):
        torch = self.torch
        started = time.time()
        if self.on_gpu:
            torch.cuda.reset_peak_memory_stats()
        pipeline = self._pipeline_for(int(num_speakers or 0), int(min_speakers or 0), int(max_speakers or 0),
                                      segmentation_step)
        result = pipeline(audio)

        turns = []
        for turn, _, speaker in result.itertracks(yield_label=True):
            label = f"SPEAKER_{int(speaker):02d}" if str(speaker).isdigit() else str(speaker)
            turns.append({"speaker": label, "start": round(float(turn.start), 3), "end": round(float(turn.end), 3)})
        turns.sort(key=lambda t: (t["start"], t["end"]))
        return {
            "engine": "diarizen",
            "model": self.model,
            "seconds": round(time.time() - started, 1),
            "device": "cuda" if self.on_gpu else "cpu",
            "peak_gpu_mb": round(torch.cuda.max_memory_allocated() / 1e6) if self.on_gpu else 0,
            "speakers": sorted({t["speaker"] for t in turns}),
            "turns": turns,
        }

    def release_after_failure(self):
        """אחרי כישלון (למשל חוסר זיכרון) משחררים הכול, כדי שהבקשה הבאה תתחיל נקי."""
        self._pipeline = None
        self._pipeline_key = None
        if self.on_gpu:
            try:
                self.torch.cuda.empty_cache()
            except Exception:
                pass


def _write(path, payload):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)


def serve(args, stdin=None, protocol=None):
    """מצב המתנה: שורת בקשה נכנסת, שורת תשובה יוצאת.

    בקשה:  {"audio": "...", "out": "...", "num_speakers": 0}
    תשובה: DIARIZEN_DONE {...}  או  DIARIZEN_FAIL הודעה
    התוכנית מסתיימת כשהשרת סוגר את הצינור (גם אם השרת נפל), או בבקשת quit.
    """
    stdin = sys.stdin if stdin is None else stdin
    protocol = sys.stdout if protocol is None else protocol
    # כל מה שהספריות מדפיסות הולך ליומן, כדי שלא יתערבב בשורות התשובה
    sys.stdout = sys.stderr

    def say(line):
        protocol.write(line + "\n")
        protocol.flush()

    began = time.time()
    try:
        runtime = Runtime(args.model, args.batch_size, args.memory_fraction, args.segmentation_step)
    except Exception as error:
        say(f"DIARIZEN_ERROR {type(error).__name__}: {error}")
        return 1
    say("DIARIZEN_READY " + json.dumps({
        "device": "cuda" if runtime.on_gpu else "cpu",
        "load_seconds": round(time.time() - began, 1),
    }))

    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            say("DIARIZEN_FAIL בקשה שאינה קריאה")
            continue
        if request.get("cmd") == "quit":
            break
        try:
            payload = runtime.diarize(
                request["audio"],
                num_speakers=request.get("num_speakers", 0),
                min_speakers=request.get("min_speakers", 0),
                max_speakers=request.get("max_speakers", 0),
                segmentation_step=request.get("segmentation_step", 0.0),
            )
            _write(request["out"], payload)
            say("DIARIZEN_DONE " + json.dumps({
                "turns": len(payload["turns"]), "speakers": len(payload["speakers"]),
                "seconds": payload["seconds"], "peak_gpu_mb": payload["peak_gpu_mb"],
            }))
        except Exception as error:
            runtime.release_after_failure()
            say(f"DIARIZEN_FAIL {type(error).__name__}: {str(error)[:400]}".replace("\n", " "))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--audio")
    parser.add_argument("--out")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--memory-fraction", type=float, default=0.6)
    parser.add_argument("--segmentation-step", type=float, default=0.0)
    parser.add_argument("--num-speakers", type=int, default=0)
    parser.add_argument("--min-speakers", type=int, default=0)
    parser.add_argument("--max-speakers", type=int, default=0)
    args = parser.parse_args(argv)

    if args.serve:
        return serve(args)
    if not args.audio or not args.out:
        parser.error("--audio and --out are required unless --serve is given")

    runtime = Runtime(args.model, args.batch_size, args.memory_fraction, args.segmentation_step)
    payload = runtime.diarize(args.audio, args.num_speakers, args.min_speakers, args.max_speakers,
                              args.segmentation_step)
    _write(args.out, payload)
    print(f"DIARIZEN_OK turns={len(payload['turns'])} speakers={len(payload['speakers'])} "
          f"seconds={payload['seconds']} peak_gpu_mb={payload['peak_gpu_mb']}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # ההודעה חוזרת לשרת דרך הפלט
        print(f"DIARIZEN_ERROR {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        sys.exit(1)
