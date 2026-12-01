"""
Whisper LoRA Fine-Tuning — runs on the user's local GPU.

Usage (standalone):
    python server/train_lora.py \
        --dataset /path/to/manifest.jsonl \
        --base-model ivrit-ai/whisper-large-v3 \
        --job-name my_lora \
        --output-dir server/lora_adapters \
        --epochs 3 --batch-size 8 --lr 1e-4

Manifest format (one JSON object per line):
    {"audio": "/abs/path/to/clip.wav", "text": "תמלול אמת בעברית"}

Audio: any format librosa can load; auto-resampled to 16kHz mono.

Output: a LoRA PEFT adapter at
    {output_dir}/{job_name}/adapter/
Plus a progress JSON at
    {output_dir}/{job_name}/progress.json    (continuously updated)

Optionally also produces a merged + CTranslate2 model ready for
faster-whisper inference at
    {output_dir}/{job_name}/ct2/
(pass --merge-and-convert).
"""

import argparse
import hashlib
import json
import os
import sys
import time
import traceback
import unicodedata
from pathlib import Path


TARGET_TERMS_PATH = Path(__file__).resolve().parent.parent / "tools" / "asr_eval" / "target_terms.txt"


def _normalize_hebrew_metric_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value)
    value = "".join(char for char in value if not 0x0591 <= ord(char) <= 0x05C7)
    return " ".join("".join(char if char.isalnum() else " " for char in value).split())


def _load_target_terms() -> list[str]:
    if not TARGET_TERMS_PATH.is_file():
        return []
    return [
        _normalize_hebrew_metric_text(line)
        for line in TARGET_TERMS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _term_recall(references: list[str], predictions: list[str], terms: list[str]) -> tuple[float | None, int]:
    reference = _normalize_hebrew_metric_text(" ".join(references))
    prediction = _normalize_hebrew_metric_text(" ".join(predictions))
    total = 0
    matched = 0
    for term in terms:
        occurrences = reference.count(term)
        if not occurrences:
            continue
        total += occurrences
        matched += min(occurrences, prediction.count(term))
    return ((100.0 * matched / total) if total else None), total


# ─────────────────────────────────────────────────────────────────────
#  Progress mirror — both stdout (line-prefixed) and progress.json
# ─────────────────────────────────────────────────────────────────────

class ProgressMirror:
    def __init__(self, path: Path):
        self.path = path
        self.state = {
            "status": "preparing",
            "progress": 0.0,
            "current_step": 0,
            "total_steps": 0,
            "current_epoch": 0.0,
            "train_loss": None,
            "eval_loss": None,
            "wer_before": None,
            "wer_after": None,
            "cer_before": None,
            "cer_after": None,
            "quality_counts": None,
            "label_source_counts": None,
            "recording_groups": 0,
            "train_recording_groups": 0,
            "eval_recording_groups": 0,
            "log_tail": "",
            "error": None,
            "updated_at": time.time(),
        }
        self._log_lines: list[str] = []
        self._flush()

    def update(self, **patch):
        self.state.update(patch)
        self.state["updated_at"] = time.time()
        self._flush()

    def log(self, msg: str):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        console_line = f"PROGRESS {line}"
        encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(console_line.encode(encoding, errors="replace").decode(encoding), flush=True)
        self._log_lines.append(line)
        if len(self._log_lines) > 200:
            self._log_lines = self._log_lines[-200:]
        self.state["log_tail"] = "\n".join(self._log_lines[-40:])
        self._flush()

    def _flush(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except Exception as e:
            print(f"PROGRESS_WRITE_ERR {e}", flush=True)


# ─────────────────────────────────────────────────────────────────────
#  Dataset loader
# ─────────────────────────────────────────────────────────────────────

def load_manifest(path: str) -> list[dict]:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            obj = json.loads(ln)
            if not obj.get("audio") or not obj.get("text"):
                continue
            if not Path(obj["audio"]).is_file():
                continue
            obj["text"] = obj["text"].strip()
            rows.append(obj)
    return rows


# ─────────────────────────────────────────────────────────────────────
#  Labels: plain text, or text with the engine's time marks
# ─────────────────────────────────────────────────────────────────────

# המנוע אינו מסוגל להפיק יותר מ-448 יחידות טקסט לקטע אחד.
MAX_LABEL_TOKENS = 448


def wants_timestamps(key: str, probability: float) -> bool:
    """האם הקטע הזה יילמד עם סימוני זמן. נקבע לפי הקטע עצמו, ולכן זהה בכל הרצה."""
    if probability <= 0:
        return False
    if probability >= 1:
        return True
    bucket = int(hashlib.sha256(str(key).encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF
    return bucket < probability


def label_ids(text: str, timed_text: str, key: str, probability: float,
              encode_plain, encode_timed, limit: int = MAX_LABEL_TOKENS) -> list[int]:
    """יחידות הטקסט שהמנוע לומד להפיק לקטע.

    בתמלול של הקלטה ארוכה המנוע מתקדם לפי סימוני הזמן שהוא עצמו מפיק. אימון רק על
    טקסט בלי סימונים מקלקל את היכולת הזאת (arXiv 2412.15726), ולכן חלק מהקטעים
    נלמדים עם הסימונים. קטע שאין לו נוסח מסומן, או שהנוסח המסומן ארוך מדי, נלמד
    בלי סימונים. נוסח ארוך מדי נחתך, וסימן הסיום נשמר.
    """
    if timed_text and wants_timestamps(key, probability):
        ids = list(encode_timed(timed_text))
        if len(ids) <= limit:
            return ids
    ids = list(encode_plain(text))
    if len(ids) > limit:
        ids = ids[: limit - 1] + ids[-1:]
    return ids


# ─────────────────────────────────────────────────────────────────────
#  Main training entrypoint
# ─────────────────────────────────────────────────────────────────────

def planned_warmup_steps(clips: int, batch_size: int, grad_accum: int, epochs: int) -> int:
    """כמה צעדי חימום: עשירית מצעדי העדכון המתוכננים, ולפחות אחד.

    קודם החימום חושב לפי מספר הקטעים (5 אחוז מהם). זה נכון רק כשכל קטע הוא צעד.
    בכרטיס קטן עובדים במנה של 2 עם צבירה של 8, כלומר 16 קטעים לצעד עדכון אחד:
    2,898 קטעים הם 181 צעדים בלבד, והחימום הישן (144 צעדים) היה בולע 80 אחוז
    מהאימון בקצב לימוד נמוך מדי.
    """
    per_step = max(1, batch_size) * max(1, grad_accum)
    steps_per_epoch = max(1, -(-max(0, clips) // per_step))
    return max(1, int(steps_per_epoch * max(1, epochs) * 0.1))


def retry_on_memory_error(action, attempts: int = 8, wait_seconds: float = 20.0, sleep=time.sleep):
    """מריץ פעולה, ואם הזיכרון אזל לרגע — ממתין ומנסה שוב, במקום להפיל את כל האימון.

    באימון הלילה הראשון בקשה של פחות משני מגה לקטע שמע נכשלה ברגע שתוכנה אחרת
    תפסה זיכרון, והאימון כולו נפל אחרי שעה של עבודה. מחסור כזה חולף תוך שניות.
    אחרי כל הניסיונות השגיאה עולה כרגיל, כדי שמחסור אמיתי לא יוסתר.
    """
    for attempt in range(attempts):
        try:
            return action()
        except MemoryError:
            if attempt == attempts - 1:
                raise
            sleep(wait_seconds)


def latest_checkpoint(checkpoints_dir) -> str | None:
    """נקודת הביניים המתקדמת ביותר שנשמרה בשלמותה, או כלום אם אין."""
    folder = Path(checkpoints_dir)
    if not folder.is_dir():
        return None
    found = []
    for item in folder.iterdir():
        name = item.name
        if item.is_dir() and name.startswith("checkpoint-") and name[11:].isdigit()                 and (item / "trainer_state.json").is_file():       # נכתב אחרון — סימן שהשמירה הושלמה
            found.append((int(name[11:]), str(item)))
    return max(found)[1] if found else None


def should_pause_now(pause_file_exists: bool, already_pausing: bool) -> bool:
    """האם להשהות עכשיו: יש בקשת השהיה, ועוד לא התחלנו לטפל בה.

    השהיה שונה מעצירה: עצירה מסיימת את האימון (מדידה, שמירה והמרה). השהיה שומרת
    נקודת ביניים בצעד הנוכחי ויוצאת מיד, כדי לפנות את כרטיס המסך ואת הזיכרון.
    ההמשך מתחיל מאותו צעד בדיוק.
    """
    return pause_file_exists and not already_pausing


def skip_epoch_end_work(pausing: bool, stopping_early: bool) -> bool:
    """האם לדלג על המדידה והשמירה שספריית האימון עושה בסוף כל מעבר על החומר.

    כשעוצרים באמצע מעבר, הספרייה מתייחסת לזה כסוף מעבר ומריצה מדידה מלאה — כשתי
    דקות וחצי שבהן כרטיס המסך עדיין תפוס. בבדיקה חיה ב-01.12.2026 השהיה ארכה בגלל
    זה כשלוש דקות במקום חצי דקה. בהשהיה אין במדידה הזאת צורך, ובעצירה מוקדמת
    ממילא נעשית מדידה סופית מיד אחריה. בסוף מעבר רגיל המדידה נשארת.
    """
    return pausing or stopping_early


def should_stop_now(started_at: float, now: float, max_hours: float, stop_file_exists: bool) -> bool:
    """האם לעצור את האימון בצורה מסודרת: עבר הזמן שהוקצב, או שהתבקשה עצירה.

    אימון לילה חייב להסתיים עם תוצאה גם אם לא הספיק את כל החומר. עצירה מסודרת
    ממשיכה להערכה, לשמירה ולהמרה — בניגוד להריגת התהליך, שמשאירה בלי כלום.
    """
    if stop_file_exists:
        return True
    return max_hours > 0 and (now - started_at) >= max_hours * 3600


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True, help="Path to manifest.jsonl")
    parser.add_argument("--eval-dataset", default="", help="Optional leakage-safe evaluation manifest")
    parser.add_argument("--dataset-meta", default="", help="Canonical dataset_meta.json with provenance and split identity")
    parser.add_argument("--base-model", default="ivrit-ai/whisper-large-v3")
    parser.add_argument("--job-name", required=True)
    parser.add_argument("--output-dir", default="server/lora_adapters")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--lora-r", type=int, default=32)
    parser.add_argument("--lora-alpha", type=int, default=64)
    parser.add_argument("--lora-dropout", type=float, default=0.05)
    parser.add_argument("--language", default="he")
    parser.add_argument("--task", default="transcribe")
    parser.add_argument("--eval-split", type=float, default=0.1,
                        help="Fraction of dataset used for evaluation (0 disables eval)")
    parser.add_argument("--max-samples", type=int, default=0,
                        help="If >0, cap dataset to this many rows (useful for smoke tests)")
    parser.add_argument("--lazy-features", action="store_true",
                        help="Prepare each clip when it is needed instead of caching all of them on disk first")
    parser.add_argument("--grad-accum", type=int, default=1,
                        help="Accumulate gradients over this many batches (small GPU: small batch, larger accumulation)")
    parser.add_argument("--gpu-memory-fraction", type=float, default=0.0,
                        help="Cap this process's share of GPU memory (e.g. 0.5). Past the cap it fails with an "
                             "error instead of spilling into system memory and freezing the machine")
    parser.add_argument("--timestamps-prob", type=float, default=0.0,
                        help="Share of training clips learned with time marks (needs 'text_timestamps' in the "
                             "manifest). Keeps long-recording transcription working after training")
    parser.add_argument("--resume", action="store_true",
                        help="Continue from the latest saved checkpoint of this job, if there is one")
    parser.add_argument("--save-steps", type=int, default=0,
                        help="Save a checkpoint every this many update steps (0 = only at the end of each epoch)")
    parser.add_argument("--save-memory", action="store_true",
                        help="Recompute activations during the backward pass instead of keeping them "
                             "(gradient checkpointing): far less GPU memory, somewhat slower")
    parser.add_argument("--max-hours", type=float, default=0.0,
                        help="Stop training gracefully after this many hours (0 = no limit); evaluation, "
                             "saving and conversion still run. A file named STOP in the job folder does the same")
    parser.add_argument("--merge-and-convert", action="store_true",
                        help="After training, merge LoRA into base and convert to CTranslate2 for faster-whisper")
    args = parser.parse_args()

    job_dir = Path(args.output_dir) / args.job_name
    job_dir.mkdir(parents=True, exist_ok=True)
    resume_from = latest_checkpoint(job_dir / "checkpoints") if args.resume else None
    earlier = {}
    if resume_from:
        try:                # המדידה שלפני האימון נעשתה בריצה הקודמת; קוראים אותה לפני שהקובץ נדרס
            earlier = json.loads((job_dir / "progress.json").read_text(encoding="utf-8"))
        except Exception:
            earlier = {}
    progress = ProgressMirror(job_dir / "progress.json")
    if resume_from:
        kept = {key: earlier.get(key) for key in ("wer_before", "cer_before", "term_recall_before", "eval_term_count")
                if earlier.get(key) is not None}
        progress.update(resumed_from=os.path.basename(resume_from), **kept)

    try:
        progress.log(f"Job '{args.job_name}' starting — base={args.base_model}")
        progress.update(status="preparing")

        # Lazy heavy imports so the file is loadable even when training deps
        # are not installed (e.g. when the Flask server just lists job status).
        import numpy as np
        import torch
        import librosa
        from datasets import Dataset
        from transformers import (
            WhisperFeatureExtractor, WhisperTokenizer, WhisperProcessor,
            WhisperForConditionalGeneration,
            Seq2SeqTrainer, Seq2SeqTrainingArguments,
            TrainerCallback,
        )
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
        import evaluate

        # ── 1. Load + validate dataset ─────────────────────────────────
        rows = load_manifest(args.dataset)
        if args.max_samples > 0:
            rows = rows[: args.max_samples]
        if len(rows) < 1:
            raise RuntimeError(f"Dataset too small: {len(rows)} valid rows. Need at least 1.")
        progress.log(f"Loaded {len(rows)} valid (audio,text) pairs")
        progress.update(dataset_size=len(rows))
        if args.dataset_meta:
            dataset_meta_path = Path(args.dataset_meta)
            if not dataset_meta_path.is_file():
                raise RuntimeError(f"Dataset metadata not found: {dataset_meta_path}")
            dataset_meta = json.loads(dataset_meta_path.read_text(encoding="utf-8"))
            if not dataset_meta.get("ready_for_training"):
                raise RuntimeError("Dataset metadata is not approved for real training")
            progress.update(
                quality_counts=dataset_meta.get("quality_counts"),
                label_source_counts=dataset_meta.get("label_source_counts"),
                recording_groups=dataset_meta.get("recording_groups", 0),
                train_recording_groups=dataset_meta.get("train_recording_groups", 0),
                eval_recording_groups=dataset_meta.get("eval_recording_groups", 0),
                dataset_fingerprint=dataset_meta.get("eval_fingerprint"),
            )

        # Keep paths as strings and decode with librosa below. Hugging Face's
        # Audio feature requires torchcodec in newer releases, which is not
        # needed for the local WAV/MP3 files used by this trainer.
        ds = Dataset.from_list(rows)
        eval_rows = load_manifest(args.eval_dataset) if args.eval_dataset else []
        if eval_rows:
            train_ds = ds
            eval_ds = Dataset.from_list(eval_rows)
            progress.log(f"Using recording-group holdout with {len(eval_rows)} evaluation pairs")
        elif args.eval_split > 0 and len(rows) >= 10:
            split = ds.train_test_split(test_size=args.eval_split, seed=42)
            train_ds, eval_ds = split["train"], split["test"]
        else:
            train_ds, eval_ds = ds, None

        if eval_rows:
            eval_identity = [
                {
                    "audio_sha256": row.get("audio_sha256") or hashlib.sha256(Path(row["audio"]).read_bytes()).hexdigest(),
                    "text": row["text"],
                    "group_id": row.get("group_id") or row.get("metadata", {}).get("groupId") or "",
                }
                for row in eval_rows
            ]
            eval_identity.sort(key=lambda row: (row["group_id"], row["audio_sha256"], row["text"]))
            eval_fingerprint = hashlib.sha256(json.dumps(
                eval_identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")).hexdigest()
            progress.update(eval_sample_count=len(eval_rows), eval_fingerprint=eval_fingerprint)

        # ── 2. Load processor + base model ─────────────────────────────
        progress.log("Loading feature extractor / tokenizer / processor…")
        feature_extractor = WhisperFeatureExtractor.from_pretrained(args.base_model)
        tokenizer = WhisperTokenizer.from_pretrained(args.base_model, language=args.language, task=args.task)
        processor = WhisperProcessor.from_pretrained(args.base_model, language=args.language, task=args.task)

        progress.log(f"Loading base model (this can take a minute)…")
        device = "cuda" if torch.cuda.is_available() else "cpu"
        dtype = torch.float16 if device == "cuda" else torch.float32
        if device == "cuda" and 0 < args.gpu_memory_fraction < 1:
            # בחלונות, חריגה מזיכרון כרטיס המסך אינה נכשלת: היא גולשת לזיכרון הרגיל,
            # והמחשב נתקע. עם התקרה, חריגה מסתיימת בשגיאה ברורה.
            torch.cuda.set_per_process_memory_fraction(args.gpu_memory_fraction)
            progress.log(f"GPU memory capped at {args.gpu_memory_fraction:.0%} of the card")
        model = WhisperForConditionalGeneration.from_pretrained(args.base_model, torch_dtype=dtype)
        model.config.forced_decoder_ids = None
        model.config.suppress_tokens = []
        # השפה והמשימה נקבעות בהגדרות ההפקה של המודל, כדי שכל הערכה — לפני האימון,
        # בסוף כל סבב ובסיום — תופק באותם תנאים בדיוק. בלי זה ההערכה שבתוך האימון
        # מזהה שפה בעצמה, והמספר שלה אינו בר־השוואה למספר שלפני האימון.
        model.generation_config.language = args.language
        model.generation_config.task = args.task
        model.generation_config.forced_decoder_ids = None
        if device == "cuda":
            model = model.to(device)

        # ── 3. Wrap with LoRA ──────────────────────────────────────────
        progress.log(f"Attaching LoRA (r={args.lora_r}, alpha={args.lora_alpha}, dropout={args.lora_dropout})")
        lora_cfg = LoraConfig(
            r=args.lora_r, lora_alpha=args.lora_alpha, lora_dropout=args.lora_dropout,
            target_modules=["q_proj", "v_proj"],
            # Whisper accepts input_features rather than input_ids. Leaving
            # task_type unset uses PEFT's generic wrapper and preserves the
            # Whisper forward signature on current PEFT releases.
            bias="none",
        )
        model = get_peft_model(model, lora_cfg)
        if args.save_memory:
            # חיסכון בזיכרון הכרטיס: במקום לשמור את תוצאות הביניים של כל שכבה עד
            # החישוב לאחור, מחשבים אותן שוב כשצריך. כך האימון נכנס גם כשתוכנות
            # אחרות מחזיקות חלק מהכרטיס, במחיר של זמן. הצורה use_reentrant=False
            # הכרחית: בצורה הישנה, כשהקלט לשכבה הראשונה אינו נלמד (וכאן הוא
            # אינו נלמד, כי המנוע עצמו קפוא), התוספת שבמקודד לא הייתה לומדת כלל.
            model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
            progress.log("Memory-saving mode: activations are recomputed on the backward pass")
        trainable, total = 0, 0
        for p in model.parameters():
            total += p.numel()
            if p.requires_grad:
                trainable += p.numel()
        progress.log(f"Trainable params: {trainable:,} / {total:,} ({100*trainable/total:.3f}%)")

        # ── 4. Preprocess (audio → log-mel; text → label ids) ──────────
        timed_tokenizer = None
        if args.timestamps_prob > 0:
            timed_tokenizer = WhisperTokenizer.from_pretrained(
                args.base_model, language=args.language, task=args.task, predict_timestamps=True)
            with_marks = sum(1 for row in train_ds
                             if row.get("text_timestamps") and wants_timestamps(row["audio"], args.timestamps_prob))
            progress.log(f"Time marks: {with_marks} of {len(train_ds)} training clips are learned with them")
            progress.update(clips_with_timestamps=with_marks)

        def _prepare(batch, training=True):
            def _load():
                audio, sampling_rate = librosa.load(batch["audio"], sr=16000, mono=True)
                return feature_extractor(audio, sampling_rate=sampling_rate).input_features[0]
            batch["input_features"] = retry_on_memory_error(_load)
            # קטעי הבדיקה נשארים תמיד בלי סימונים, כדי שהציון יהיה בר־השוואה.
            batch["labels"] = label_ids(
                batch["text"], batch.get("text_timestamps") or "", batch["audio"],
                args.timestamps_prob if training and timed_tokenizer is not None else 0.0,
                lambda value: tokenizer(value).input_ids,
                lambda value: timed_tokenizer(value).input_ids)
            return batch

        def _prepare_eval(batch):
            return _prepare(batch, training=False)

        if args.lazy_features:
            # הכנה לפי דרישה: כל קטע הופך לתמונת צלילים רק ברגע שהאימון מבקש אותו.
            # ההכנה מראש שומרת כמגה וחצי לכל קטע — אלפי קטעים ממלאים את הדיסק.
            def _on_demand(training):
                def transform(batch):
                    timed = batch.get("text_timestamps") or [""] * len(batch["audio"])
                    prepared = [_prepare({"audio": audio, "text": text, "text_timestamps": marks}, training)
                                for audio, text, marks in zip(batch["audio"], batch["text"], timed)]
                    return {"input_features": [item["input_features"] for item in prepared],
                            "labels": [item["labels"] for item in prepared]}
                return transform

            progress.log("Audio will be prepared on demand (no pre-processing cache)")
            train_ds = train_ds.with_transform(_on_demand(True))
            if eval_ds is not None:
                eval_ds = eval_ds.with_transform(_on_demand(False))
        else:
            progress.log("Pre-processing audio (mel spectrograms)…")
            train_ds = train_ds.map(_prepare, remove_columns=train_ds.column_names, num_proc=1)
            if eval_ds is not None:
                eval_ds = eval_ds.map(_prepare_eval, remove_columns=eval_ds.column_names, num_proc=1)

        # ── 5. Data collator ───────────────────────────────────────────
        class DataCollatorSpeechSeq2SeqWithPadding:
            def __init__(self, processor):
                self.processor = processor

            def __call__(self, features):
                input_features = [{"input_features": f["input_features"]} for f in features]
                batch = self.processor.feature_extractor.pad(input_features, return_tensors="pt")
                batch["input_features"] = batch["input_features"].to(dtype=dtype)
                label_features = [{"input_ids": f["labels"]} for f in features]
                labels_batch = self.processor.tokenizer.pad(label_features, return_tensors="pt")
                labels = labels_batch["input_ids"].masked_fill(
                    labels_batch.attention_mask.ne(1), -100
                )
                if (labels[:, 0] == self.processor.tokenizer.bos_token_id).all().cpu().item():
                    labels = labels[:, 1:]
                batch["labels"] = labels
                return batch

        collator = DataCollatorSpeechSeq2SeqWithPadding(processor=processor)

        # ── 6. Metrics (WER/CER) ───────────────────────────────────────
        metric_wer = evaluate.load("wer")
        metric_cer = evaluate.load("cer")
        target_terms = _load_target_terms()

        def compute_metrics(pred):
            pred_ids = pred.predictions
            label_ids = pred.label_ids
            label_ids[label_ids == -100] = tokenizer.pad_token_id
            pred_str = tokenizer.batch_decode(pred_ids, skip_special_tokens=True)
            label_str = tokenizer.batch_decode(label_ids, skip_special_tokens=True)
            wer = 100 * metric_wer.compute(predictions=pred_str, references=label_str)
            cer = 100 * metric_cer.compute(predictions=pred_str, references=label_str)
            recall, term_count = _term_recall(label_str, pred_str, target_terms)
            metrics = {"wer": wer, "cer": cer, "term_count": term_count}
            if recall is not None:
                metrics["term_recall"] = recall
            return metrics

        # ── 8. Trainer + progress callback ─────────────────────────────
        pause_state = {"paused": False, "stopping": False}

        class ProgressCallback(TrainerCallback):
            def on_train_begin(self, args_, state, control, **kw):
                self.started_at = time.time()
                progress.update(status="training", total_steps=state.max_steps or 0)
                progress.log(f"Training started — {state.max_steps} steps planned")

            def on_epoch_end(self, args_, state, control, **kw):
                if skip_epoch_end_work(pause_state["paused"], pause_state["stopping"]):
                    control.should_evaluate = False
                    control.should_save = False

            def on_step_end(self, args_, state, control, **kw):
                if should_pause_now((job_dir / "PAUSE").exists(), pause_state["paused"]):
                    pause_state["paused"] = True
                    progress.log(f"Pausing at step {state.global_step} — saving a checkpoint and releasing the GPU")
                    control.should_save = True               # נקודת ביניים בצעד הזה בדיוק
                    control.should_training_stop = True
                if should_stop_now(self.started_at, time.time(), args.max_hours, (job_dir / "STOP").exists()):
                    if not control.should_training_stop:
                        progress.log(f"Stopping gracefully at step {state.global_step} "
                                     f"(time budget reached or STOP requested)")
                        progress.update(stopped_early=True, stopped_at_step=state.global_step)
                    pause_state["stopping"] = True
                    control.should_training_stop = True
                if state.max_steps:
                    pct = (state.global_step / state.max_steps) * 100
                else:
                    pct = 0
                patch = {
                    "current_step": state.global_step,
                    "total_steps": state.max_steps,
                    "current_epoch": float(state.epoch or 0),
                    "progress": round(pct, 2),
                }
                if state.log_history:
                    last = state.log_history[-1]
                    if "loss" in last:
                        patch["train_loss"] = last["loss"]
                    if "eval_loss" in last:
                        patch["eval_loss"] = last["eval_loss"]
                progress.update(**patch)

            def on_log(self, args_, state, control, logs=None, **kw):
                if logs:
                    keep = {k: v for k, v in logs.items() if k in ("loss", "eval_loss", "eval_wer", "eval_cer", "learning_rate")}
                    if keep:
                        progress.log(" ".join(f"{k}={v}" for k, v in keep.items()))

        train_args = Seq2SeqTrainingArguments(
            output_dir=str(job_dir / "checkpoints"),
            per_device_train_batch_size=args.batch_size,
            per_device_eval_batch_size=max(1, args.batch_size // 2),
            gradient_accumulation_steps=max(1, args.grad_accum),
            learning_rate=args.lr,
            warmup_steps=planned_warmup_steps(len(train_ds), args.batch_size, args.grad_accum, args.epochs),
            num_train_epochs=args.epochs,
            fp16=device == "cuda",
            eval_strategy="epoch" if eval_ds is not None else "no",
            save_strategy="steps" if args.save_steps > 0 else "epoch",
            save_steps=args.save_steps if args.save_steps > 0 else 500,
            save_total_limit=2,
            logging_steps=10,
            report_to=[],
            predict_with_generate=True,
            generation_max_length=225,
            remove_unused_columns=False,
            label_names=["labels"],
        )

        trainer = Seq2SeqTrainer(
            args=train_args,
            model=model,
            train_dataset=train_ds,
            eval_dataset=eval_ds,
            data_collator=collator,
            compute_metrics=compute_metrics if eval_ds is not None else None,
            processing_class=processor.feature_extractor,
            callbacks=[ProgressCallback()],
        )

        # ── 7. מדידה לפני האימון ───────────────────────────────────────
        # נעשית באותו כלי, על אותם קטעים ובאותן הגדרות כמו המדידה שאחרי האימון.
        # קודם היא נעשתה בלולאה נפרדת עם הגדרות הפקה אחרות, והמספרים לא היו
        # ברי־השוואה.
        if resume_from:
            progress.log(f"Resuming from {os.path.basename(resume_from)} — the baseline measured earlier is kept")
        if eval_ds is not None and not resume_from:
            progress.log("Running baseline evaluation (WER/CER before training)…")
            try:
                before = trainer.evaluate()
                wer_before, cer_before = before.get("eval_wer"), before.get("eval_cer")
                progress.log(f"Baseline  WER={wer_before:.2f}%  CER={cer_before:.2f}%")
                progress.update(
                    wer_before=wer_before,
                    cer_before=cer_before,
                    term_recall_before=before.get("eval_term_recall"),
                    eval_term_count=before.get("eval_term_count", 0),
                )
            except Exception as e:
                progress.log(f"Baseline eval skipped: {e}")

        # ── 9. Train ───────────────────────────────────────────────────
        trainer.train(resume_from_checkpoint=resume_from) if resume_from else trainer.train()
        if pause_state["paused"]:
            # בלי מדידה, בלי שמירת תוספת ובלי המרה: אלה שייכים לסיום. היציאה כאן היא
            # מה שמפנה את כרטיס המסך; ההפעלה הבאה ממשיכה מנקודת הביניים שנשמרה עכשיו.
            progress.update(status="paused", paused_at_step=trainer.state.global_step)
            progress.log(f"Paused at step {trainer.state.global_step}. Run again with --resume to continue.")
            sys.exit(0)
        progress.log("Training loop finished.")

        # ── 10. Final eval ─────────────────────────────────────────────
        if eval_ds is not None:
            progress.log("Running final evaluation…")
            metrics = trainer.evaluate()
            progress.update(
                wer_after=metrics.get("eval_wer"),
                cer_after=metrics.get("eval_cer"),
                term_recall_after=metrics.get("eval_term_recall"),
                eval_term_count=metrics.get("eval_term_count", 0),
                eval_loss=metrics.get("eval_loss"),
            )
            progress.log(f"Final  WER={metrics.get('eval_wer'):.2f}%  CER={metrics.get('eval_cer'):.2f}%")

        # ── 11. Save adapter ───────────────────────────────────────────
        adapter_path = job_dir / "adapter"
        adapter_path.mkdir(parents=True, exist_ok=True)
        model.save_pretrained(str(adapter_path))
        processor.save_pretrained(str(adapter_path))
        progress.log(f"LoRA adapter saved to {adapter_path}")
        progress.update(adapter_path=str(adapter_path))

        # ── 12. Optional merge + CT2 conversion for faster-whisper ────
        if args.merge_and_convert:
            try:
                progress.update(status="merging")
                progress.log("Merging LoRA weights into base model…")
                merged_dir = job_dir / "merged_hf"
                merged_dir.mkdir(parents=True, exist_ok=True)
                merged = model.merge_and_unload()
                merged.save_pretrained(str(merged_dir), safe_serialization=True)
                processor.save_pretrained(str(merged_dir))
                processor_config = merged_dir / "processor_config.json"
                legacy_preprocessor_config = merged_dir / "preprocessor_config.json"
                if processor_config.is_file() and not legacy_preprocessor_config.is_file():
                    processor_data = json.loads(processor_config.read_text(encoding="utf-8"))
                    feature_config = processor_data.get("feature_extractor", processor_data)
                    legacy_preprocessor_config.write_text(
                        json.dumps(feature_config, ensure_ascii=False, indent=2), encoding="utf-8"
                    )

                progress.update(status="converting")
                progress.log("Converting merged model → CTranslate2 (for faster-whisper)…")
                ct2_dir = job_dir / "ct2"
                from ctranslate2.converters import TransformersConverter  # noqa: WPS433
                conv = TransformersConverter(model_name_or_path=str(merged_dir), copy_files=["tokenizer.json", "preprocessor_config.json"])
                conv.convert(output_dir=str(ct2_dir), quantization="float16" if device == "cuda" else "int8", force=True)
                progress.update(ct2_model_path=str(ct2_dir))
                progress.log(f"CT2 model ready at {ct2_dir}")
                # הקובץ הממוזג הוא שלב ביניים של כ-1.6 גיגה. אחרי המרה מוצלחת אין בו
                # צורך: התוספת עצמה שמורה, וממנה אפשר לשחזר אותו. הכונן הראשי כמעט מלא.
                import shutil
                shutil.rmtree(merged_dir, ignore_errors=True)
                progress.log("Removed the intermediate merged model to save disk space")
            except Exception as e:
                progress.log(f"Merge/convert failed (adapter still saved): {e}")

        progress.update(status="done", progress=100.0)
        progress.log("✅ Job complete.")
        sys.exit(0)

    except Exception as e:
        tb = traceback.format_exc(limit=8)
        progress.log(f"❌ FAILED: {e}\n{tb}")
        progress.update(status="failed", error=str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
