# -*- coding: utf-8 -*-
"""מודל שפה מקומי וחינמי בתפקיד המתקן, כדי למדוד אותו מול המתקן שבענן.

למה: התיקון בענן עולה כסף ושולח את התמלול החוצה. מודל עברי חינמי שרץ במחשב
(למשל המשפחה החדשה של דיקטה) היה פותר את שניהם — אם האיכות שלו מספיקה. את זה
אי אפשר לנחש, רק למדוד, ובאותו סרגל בדיוק.

איך: הרכיב הזה מתחזה ל"לקוח" של הממשק שבענן. כלי המדידה הקיים קורא לו באותה
צורה (אותה הנחיה, אותם קטעים, אותה ספירה), ולכן ההבדל היחיד בין המדידות הוא המודל.

המודל נטען ממחסן המודלים המשותף של המחשב, ואינו מוריד דבר בעצמו.
"""
from __future__ import annotations

from types import SimpleNamespace


def as_chat(system, messages) -> list[dict]:
    """ההנחיה וההודעות בצורה שמודל מקומי מצפה לה. ההנחיה מגיעה כרשימת חלקים או כמחרוזת."""
    if isinstance(system, str):
        instruction = system
    else:
        instruction = "\n".join(part.get("text", "") for part in (system or []))
    chat = [{"role": "system", "content": instruction}] if instruction.strip() else []
    return chat + [{"role": message["role"], "content": message["content"]} for message in messages]


class _Stream:
    """תשובה אחת, בצורה שכלי המדידה קורא: זרם טקסט והודעה מסכמת."""

    def __init__(self, text: str, went_in: int, came_out: int, cut: bool):
        self.text_stream = [text]
        self._final = SimpleNamespace(stop_reason="max_tokens" if cut else "end_turn",
                                      usage=SimpleNamespace(input_tokens=went_in, output_tokens=came_out))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def get_final_message(self):
        return self._final


class LocalClient:
    """לקוח שמריץ מודל מקומי במקום לפנות לענן.

    generate(chat, max_tokens) מחזיר (טקסט, יחידות נכנסות, יחידות יוצאות, האם נקטע).
    בבדיקות מזריקים פונקציה מדומה; בהרצה אמיתית נטען מודל (ראו load_generator).
    """

    def __init__(self, generate, answer_limit: int | None = None):
        self._generate = generate
        self._limit = answer_limit
        self.messages = SimpleNamespace(stream=self._stream)

    def _stream(self, model=None, max_tokens=4000, system=None, messages=(), **_ignored):
        # הגדרות החשיבה של המודלים שבענן אינן רלוונטיות כאן, ולכן מתעלמים מהן
        limit = min(max_tokens, self._limit) if self._limit else max_tokens
        text, went_in, came_out, cut = self._generate(as_chat(system, list(messages)), limit)
        return _Stream(text.strip(), went_in, came_out, cut)


OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_CONTEXT = 12288        # ההנחיה (כ-1,200 יחידות), קטע של 700 מילים, והתשובה — עם מרווח


def ollama_generator(model: str, url: str = OLLAMA_URL, post=None, context: int = OLLAMA_CONTEXT):
    """פונקציית יצירה שפונה לתוכנת ההרצה המקומית (אותה תוכנה שהאתר מתחבר אליה).

    כך מה שנמדד הוא בדיוק מה שירוץ באתר: אותה תוכנה, אותו קובץ מודל, אותן הגדרות.
    החום מכובה (0), כדי ששתי הרצות על אותו קטע יחזירו אותה תשובה.
    """
    if post is None:
        import requests
        post = requests.post

    def generate(chat: list[dict], max_tokens: int):
        response = post(f"{url}/api/chat", timeout=3600, json={
            "model": model, "messages": chat, "stream": False,
            "options": {"temperature": 0, "num_predict": max_tokens, "num_ctx": context}})
        response.raise_for_status()
        body = response.json()
        text = (body.get("message") or {}).get("content") or ""
        return (text, int(body.get("prompt_eval_count") or 0), int(body.get("eval_count") or 0),
                body.get("done_reason") == "length")

    return generate


def load_generator(repo: str, device: str | None = None):
    """טוען מודל ממחסן המודלים המשותף ומחזיר פונקציית יצירה. לא מוריד: אם המודל חסר — שגיאה."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(repo, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(repo, local_files_only=True, torch_dtype="auto",
                                                 device_map=device)
    model.eval()

    def generate(chat: list[dict], max_tokens: int):
        ids = tokenizer.apply_chat_template(chat, add_generation_prompt=True, return_tensors="pt").to(model.device)
        with torch.inference_mode():
            out = model.generate(ids, max_new_tokens=max_tokens, do_sample=False)
        new = out[0, ids.shape[1]:]
        ended = len(new) > 0 and int(new[-1]) == tokenizer.eos_token_id
        cut = len(new) >= max_tokens and not ended
        return tokenizer.decode(new, skip_special_tokens=True), int(ids.shape[1]), int(len(new)), cut

    return generate
