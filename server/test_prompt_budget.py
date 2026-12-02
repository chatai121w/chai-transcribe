# -*- coding: utf-8 -*-
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))


class PromptBudgetTests(unittest.TestCase):
    """הרמזים נחתכים לפי יחידות המנוע. עד 02.12.2026 השדה נקרא מהמקום הלא נכון, והם נחתכו לפי אותיות."""

    def setUp(self):
        from transcribe_server import _fit_whisper_prompt_budget
        self.fit = _fit_whisper_prompt_budget
        tokenizer = SimpleNamespace(
            encode=lambda text: SimpleNamespace(ids=list(text.encode("utf-8"))),
            decode=lambda ids: bytes(ids).decode("utf-8", "ignore"),
        )
        # כמו מנוע אמיתי: השדה על המנוע עצמו, ולא על המנוע הפנימי
        self.model = SimpleNamespace(hf_tokenizer=tokenizer, max_length=448, model=object())

    def test_short_hints_are_untouched(self):
        self.assertEqual(self.fit(self.model, "abc", "d, e"), ("abc", "d, e"))

    def test_together_they_stay_inside_the_shared_budget(self):
        prompt, hotwords = self.fit(self.model, "p" * 300, "h" * 600)
        self.assertEqual(len(prompt), 95)  # 96 יחידות, ואחת היא הרווח הפותח
        self.assertLessEqual(len(prompt) + 1 + len(hotwords) + 1, 448 // 2 - 16)


if __name__ == "__main__":
    unittest.main()
