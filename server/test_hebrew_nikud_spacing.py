# -*- coding: utf-8 -*-
"""ניקוד להקראה (phonikud): טקסט ארוך שומר את ירידות השורה ואת הפסקאות.

בעבר טקסט ארוך מ-MAX_CHUNK (1,800 תווים) נחתך לקטעים, והקטעים חוברו ברווח אחד: כל ירידות
השורה והפסקאות נעלמו מהטקסט המנוקד שהמשתמש אמור לעבור עליו. התיקון לא נוגע בחיתוך: המנקד
מקבל בדיוק את אותם קטעים, ורק אחר כך מוחזרים הרווחים המקוריים. על המנקד האמיתי (08.12.2026)
הניקוד יצא זהה לגמרי לקוד הקודם (0 מילים שונות מתוך 4,000), וכל ירידות השורה חזרו.
כאן המנקד מדומה: מוסיף פתח אחרי כל אות עברית, וסימן עזר "|" אחרי כל מילה, ולא שומר רווחים.
"""
import re
import unittest

import hebrew_nikud as hn

PATAH = "ַ"


class _FakePhonikud:
    def __init__(self):
        self.inputs = []

    def add_diacritics(self, text):
        self.inputs.append(text)
        words = text.split()                     # כמו מנקד שלא שומר רווחים כפולים
        return " ".join("".join(c + (PATAH if "א" <= c <= "ת" else "") for c in w) + "|" for w in words)


def make(model):
    nikud = hn.HebrewNikud(model_dir="/nonexistent")
    nikud._model = model
    nikud.load = lambda: None
    return nikud


class RestoreSpacingTest(unittest.TestCase):
    def test_line_breaks_paragraphs_and_double_spaces_come_back(self):
        original = "שלום  עולם\n\nמה שלומך\nהיום"
        vocalized = "שַׁלַוֹםַ עַוֹלַםַ מַהַ שַׁלַוֹמַךְ הַיַּוֹםַ"
        restored = hn.restore_spacing(original, vocalized)
        self.assertEqual(re.sub("[֑-ׇ|]", "", restored), original)

    def test_existing_nikud_in_the_source_is_replaced_by_the_model(self):
        self.assertEqual(hn.restore_spacing("שָׁלוֹם\nעולם", "שַׁלַוַםַ עַוַלַםַ"), "שַׁלַוַםַ\nעַוַלַםַ")

    def test_helper_marks_stay_with_their_letter(self):
        self.assertEqual(hn.restore_spacing("אב\nגד", "אַבַ| גַדַ|"), "אַבַ|\nגַדַ|")

    def test_any_mismatch_falls_back_to_the_model_output(self):
        for original, vocalized in (("אב\nג", "אַבַּ דַ"), ("אב\nג", "אַבַ"), ("אב", "אַבַ גַ")):
            with self.subTest(original=original):
                self.assertEqual(hn.restore_spacing(original, vocalized), vocalized)


class AddNikudSpacingTest(unittest.TestCase):
    def test_short_text_goes_to_the_model_once_unchanged(self):
        model = _FakePhonikud()
        text = "שלום עולם\nמה שלומך"
        make(model).add_nikud(text)
        self.assertEqual(model.inputs, [text])

    def test_long_text_keeps_every_line_and_paragraph(self):
        model = _FakePhonikud()
        paragraph = "אמר רבא הלכה כרבי יוחנן. " * 30
        text = "\n\n".join([paragraph.strip()] * 4) + "\nשורה אחרונה"
        self.assertGreater(len(text), hn.MAX_CHUNK)
        result = make(model).add_nikud(text, keep_helpers=False)
        self.assertGreater(len(model.inputs), 1, "טקסט ארוך אמור להיחתך לקטעים")
        self.assertEqual(model.inputs, hn.HebrewNikud._split_chunks(text), "המנקד חייב לקבל בדיוק אותם קטעים כמו קודם")
        self.assertEqual(re.sub("[֑-ׇ]", "", result), text)
        self.assertEqual(result.count("\n"), text.count("\n"))


if __name__ == "__main__":
    unittest.main()
