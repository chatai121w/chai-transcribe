# -*- coding: utf-8 -*-
"""בדיקות למתאם של מודל שפה מקומי. אף בדיקה אינה טוענת מודל."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
sys.path.insert(0, os.path.join(HERE, "server"))

import text_correction as tc  # noqa: E402
from local_corrector import LocalClient, as_chat  # noqa: E402


def fixer(chat, max_tokens):
    """מודל מדומה: מתקן מילה אחת ומדווח על צריכה."""
    return chat[-1]["content"].replace("אברייסה", "הברייתא"), 40, 12, False


def test_the_instruction_becomes_a_system_turn_whether_it_came_as_parts_or_as_text():
    parts = [{"type": "text", "text": "תקן", "cache_control": {"type": "ephemeral"}}]
    user = [{"role": "user", "content": "קטע"}]
    assert as_chat(parts, user) == [{"role": "system", "content": "תקן"}, {"role": "user", "content": "קטע"}]
    assert as_chat("תקן", user)[0] == {"role": "system", "content": "תקן"}
    assert as_chat("", user) == [{"role": "user", "content": "קטע"}]        # בלי הנחיה אין תור ריק


def test_the_measuring_tool_can_use_a_local_model_exactly_like_the_cloud_one():
    client = LocalClient(fixer)
    text, went_in, came_out, cut = tc.correct_chunk(client, "local:x", "תקן", "אמר אברייסה דרבי.", 8000)
    assert (text, went_in, came_out, cut) == ("אמר הברייתא דרבי.", 40, 12, False)


def test_a_whole_transcript_goes_through_the_same_chunking_and_comes_back_in_order():
    source = " ".join(f"משפט מספר {number} על אברייסה." for number in range(400))
    result = tc.correct_text(LocalClient(fixer), "local:x", "תקן", source, workers=1)
    assert result["chunks"] > 1 and result["truncated"] == 0
    assert result["text"] == source.replace("אברייסה", "הברייתא")


def test_an_answer_that_hit_the_length_limit_keeps_the_original_chunk():
    cut_off = LocalClient(lambda chat, limit: ("חצי תשובה", 40, limit, True))
    text, _, _, cut = tc.correct_chunk(cut_off, "local:x", "תקן", "הקטע המקורי.", 8000)
    assert cut is True and text == "הקטע המקורי."            # אחרת מאות מילים היו נספרות כהשמטות


def test_the_local_answer_limit_caps_what_the_tool_asked_for():
    seen = []
    client = LocalClient(lambda chat, limit: (seen.append(limit) or "x", 1, 1, False), answer_limit=3000)
    tc.correct_chunk(client, "local:x", "תקן", "קטע.", 8000)
    assert seen == [3000]


def test_a_local_model_costs_nothing():
    assert tc.cost_in_dollars("local:dicta-il/DictaLM-3.0-1.7B-Instruct-W4A16", 1_000_000, 1_000_000) == 0


# ── דרך תוכנת ההרצה המקומית ────────────────────────────────────────────

class _Answer:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self._body


def test_the_runner_program_gets_the_chat_with_randomness_off_and_enough_room():
    from local_corrector import ollama_generator
    sent = []

    def post(url, json=None, timeout=None):
        sent.append((url, json))
        return _Answer({"message": {"content": " טקסט מתוקן "}, "prompt_eval_count": 900, "eval_count": 300,
                        "done_reason": "stop"})

    generate = ollama_generator("dicta-12b", "http://127.0.0.1:11434", post)
    assert generate([{"role": "user", "content": "קטע"}], 4000) == (" טקסט מתוקן ", 900, 300, False)
    url, body = sent[0]
    assert url == "http://127.0.0.1:11434/api/chat"
    assert body["model"] == "dicta-12b" and body["stream"] is False
    assert body["options"]["temperature"] == 0               # אחרת שתי מדידות של אותו קטע לא יהיו זהות
    assert body["options"]["num_predict"] == 4000
    assert body["options"]["num_ctx"] >= 8000                 # ברירת המחדל של התוכנה קטנה מדי וחותכת את ההנחיה


def test_an_answer_the_runner_program_cut_at_the_limit_is_reported_as_cut():
    from local_corrector import ollama_generator
    cut = ollama_generator("m", post=lambda url, json=None, timeout=None: _Answer(
        {"message": {"content": "חצי"}, "prompt_eval_count": 1, "eval_count": 4000, "done_reason": "length"}))
    client = LocalClient(cut)
    text, _, _, was_cut = tc.correct_chunk(client, "local:m", "תקן", "הקטע המקורי.", 4000)
    assert was_cut is True and text == "הקטע המקורי."
