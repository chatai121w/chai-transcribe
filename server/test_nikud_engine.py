# -*- coding: utf-8 -*-
"""ניקוד אוטומטי: שורה ארוכה לא מפילה את הניקוד, ושום אות לא משתנה.

המודל (dicta-il/dictabert-large-char-menaked) מקבל עד 2,048 מקומות. בעבר כל שורה נשלחה
כמו שהיא, ופסקת תמלול בלי ירידת שורה עברה את הגבול: "index out of range", והניקוד של כל
הטקסט נכשל. כאן המודל מדומה, עם גבול קטן, ומתנהג כמו האמיתי מעבר לגבול.
המודל המדומה לא דורש torch, ולכן הבדיקות רצות גם בגיטהאב.
"""
import contextlib
import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import nikud_engine as ne

PATAH, MAT = "ַ", "<MAT>"


class _Tensor:
    def __init__(self, data, device=None):
        self.data = data


class _Argmax:
    def __init__(self, data):
        self._data = data

    def argmax(self, dim=-1):
        return SimpleNamespace(tolist=lambda: self._data)


class _FakeModel:
    """כמו BERT: יותר מקומות מ-max_position_embeddings זורק IndexError."""

    def __init__(self, positions=64):
        self.device = "cpu"
        self.config = SimpleNamespace(max_position_embeddings=positions, nikud_classes=["", PATAH, MAT],
                                      shin_classes=["ׁ", "ׂ"], mat_lect_token=MAT)
        self.calls = []

    def forward(self, input_ids, attention_mask, return_dict=True):
        self.calls.append([list(row) for row in input_ids.data])
        length = len(input_ids.data[0])
        if length > self.config.max_position_embeddings:
            raise IndexError("index out of range in self")
        nikud = [[1] * length for _ in input_ids.data]       # פתח לכל אות
        shin = [[0] * length for _ in input_ids.data]        # שי"ן ימנית
        return SimpleNamespace(logits=SimpleNamespace(nikud_logits=_Argmax(nikud), shin_logits=_Argmax(shin)))


class _FakeTokenizer:
    cls_token_id, sep_token_id, pad_token_id = 1, 2, 0

    def convert_tokens_to_ids(self, char):
        return 3 + (ord(char) % 50)


def strip(text):
    return ne._remove_nikud(text)


class NikudEngineTest(unittest.TestCase):
    def setUp(self):
        self.model = _FakeModel(positions=64)
        fake_torch = types.ModuleType("torch")
        fake_torch.tensor = _Tensor
        fake_torch.no_grad = contextlib.nullcontext
        for stub in (patch.object(ne, "_model", self.model), patch.object(ne, "_tokenizer", _FakeTokenizer()),
                     patch.object(ne, "_ensure_loaded", lambda: None),
                     patch.dict(sys.modules, {"torch": fake_torch})):
            stub.start()
            self.addCleanup(stub.stop)
        self.limit = getattr(ne, "_max_chars_per_sequence", lambda: 62)()

    def test_the_limit_comes_from_the_model(self):
        self.assertEqual(self.limit, 62)

    def test_short_text_is_vocalized_letter_by_letter(self):
        self.assertEqual(ne.add_nikud("שבת שלום"), "שׁ" + PATAH + "ב" + PATAH + "ת" + PATAH + " "
                         + "שׁ" + PATAH + "ל" + PATAH + "ו" + PATAH + "ם" + PATAH)

    def test_short_lines_go_to_the_model_exactly_as_before(self):
        """טקסט שכל שורותיו בתוך הגבול: קריאה אחת למודל, עם אותן שורות בדיוק."""
        text = "אמר רבא\n\nהלכה כרבי יוחנן\nשבת דף ב"
        ne.add_nikud(text)
        self.assertEqual(len(self.model.calls), 1)
        expected_rows = len([line for line in text.split("\n") if line.strip()])
        self.assertEqual(len(self.model.calls[0]), expected_rows)

    def test_a_long_paragraph_no_longer_fails(self):
        words = ["אמר", "רבא", "הלכה", "כרבי", "יוחנן", "ואמר", "רב", "פפא"]
        paragraph = " ".join(words[i % len(words)] for i in range(120))          # כ-500 תווים
        text = "כותרת\n" + paragraph + "\nסוף"
        result = ne.add_nikud(text)
        self.assertEqual(strip(result), text, "אות השתנתה, נוספה או נמחקה")
        self.assertEqual(result.count("\n"), 2, "מבנה השורות השתנה")
        self.assertTrue(all(len(row) <= self.model.config.max_position_embeddings
                            for call in self.model.calls for row in call))
        self.assertEqual(len(self.model.calls), 1, "כל החלקים נשלחים יחד, כמו שורות רגילות")

    def test_existing_nikud_is_not_counted_and_the_text_is_kept(self):
        line = ("שָׁלוֹם עֲלֵיכֶם " * 20).strip()
        result = ne.add_nikud(line)
        self.assertEqual(strip(result), strip(line))

    def test_a_long_word_without_spaces_is_cut_hard(self):
        word = "א" * 200
        self.assertEqual(strip(ne.add_nikud(word)), word)


class SplitLongLineTest(unittest.TestCase):
    def test_joined_pieces_are_the_original_line(self):
        for line in ("קצר", "אמר רבא " * 40, "א" * 130, "שָׁלוֹם " * 50, " רווח בהתחלה " * 30):
            with self.subTest(line=line[:20]):
                pieces = ne._split_long_line(line, 50)
                self.assertEqual("".join(pieces), line)
                self.assertTrue(all(len(ne._remove_nikud(piece)) <= 50 for piece in pieces))

    def test_splits_between_words_when_possible(self):
        pieces = ne._split_long_line("אמר רבא " * 40, 50)
        self.assertTrue(all(piece.endswith(" ") for piece in pieces[:-1]), pieces)

    def test_a_line_within_the_limit_is_untouched(self):
        line = "אמר רבא הלכה"
        self.assertEqual(ne._split_long_line(line, 50), [line])


if __name__ == "__main__":
    unittest.main()
