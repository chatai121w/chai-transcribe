# -*- coding: utf-8 -*-
"""בדיקות לכלי סוגי השגיאות: כל סוג מזוהה, טעויות אמיתיות לא מוסתרות, והספירה זהה לסרגל הרגיל."""
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

import lesson_error_types as t  # noqa: E402
from lesson_benchmark import score_words  # noqa: E402
from regression_check import normalise  # noqa: E402


class ClassifyTest(unittest.TestCase):
    def kind(self, reference, hypothesis):
        return t.classify(reference, hypothesis)

    def test_spelling_only(self):
        for reference, hypothesis in (("קורבן", "קרבן"), ("קודשים", "קדשים"), ("ייתכן", "יתכן")):
            with self.subTest(reference=reference):
                self.assertEqual(self.kind(reference, hypothesis), t.MATRES)

    def test_real_errors_are_not_hidden_as_spelling(self):
        """מה שהסרגל המקל מאחד בטעות נשאר כאן טעות שמיעה."""
        for reference, hypothesis in (("אומר", "אמר"), ("הוא", "היא"), ("תקופות", "תוקפות"),
                                      ("רבא", "רבה"), ("תנן", "תניא")):
            with self.subTest(reference=reference):
                self.assertNotIn(self.kind(reference, hypothesis), t.SPELLING_KINDS)

    def test_words_the_shared_rule_merges_are_not_spelling_here(self):
        """same_word (hebrew_spelling.py) מאחד את כל אלה. הכלי עבר ב-08.12.2026 לרשימה סגורה מהתלמוד,
        ולכן הם נספרים כשמיעה: שני שמות, ו החיבור, זמן, תואר, א שנמחקה."""
        for reference, hypothesis in (("אליעזר", "אלעזר"), ("חכמים", "וחכמים"), ("עושה", "עשה"),
                                      ("נותן", "נתן"), ("דרבי", "דרב"), ("שאינה", "שנה")):
            with self.subTest(reference=reference):
                self.assertNotEqual(self.kind(reference, hypothesis), t.MATRES)

    def test_talmud_spelling_pairs_the_shared_rule_misses(self):
        """אפילו/אפלו הוא הזוג הנפוץ בתלמוד (3,477 מופעים), ו-same_word מפספס אותו."""
        for reference, hypothesis in (("אפילו", "אפלו"), ("חייב", "חיב"), ("איכא", "אכא")):
            with self.subTest(reference=reference):
                self.assertEqual(self.kind(reference, hypothesis), t.MATRES)

    def test_abbreviations_and_numbers(self):
        self.assertEqual(self.kind("לג", "33"), t.ABBREVIATION)
        self.assertEqual(self.kind("33", "לג"), t.ABBREVIATION)
        self.assertEqual(self.kind("עמוד", "ע"), t.ABBREVIATION)
        self.assertNotEqual(self.kind("לג", "גל"), t.ABBREVIATION, "שתי מילים עם אותו ערך הן לא מספר")

    def test_prefix(self):
        self.assertEqual(self.kind("ואמר", "אמר"), t.PREFIX)
        self.assertEqual(self.kind("אמר", "ואמר"), t.PREFIX)
        self.assertEqual(self.kind("בשבת", "שבת"), t.PREFIX)

    def test_ashkenazi_letters(self):
        for reference, hypothesis in (("שבת", "שבס"), ("אמת", "עמס"), ("תוספות", "תוספוס"), ("בית", "בייס")):
            with self.subTest(reference=reference):
                self.assertIn(self.kind(reference, hypothesis), (t.ASHKENAZI, t.MATRES, t.OTHER))
        self.assertEqual(self.kind("שבת", "שבס"), t.ASHKENAZI)
        self.assertEqual(self.kind("אמת", "עמס"), t.ASHKENAZI)
        self.assertEqual(self.kind("תוספות", "תוספוס"), t.ASHKENAZI)

    def test_identical_words_are_not_an_error(self):
        with self.assertRaises(ValueError):
            t.classify("שבת", "שבת")


class BreakdownTest(unittest.TestCase):
    def test_every_spoken_word_is_counted_once(self):
        reference = normalise("אמר רבא קורבן כשאמר עמוד ב ואמר שבת הלכה כרבי יוחנן ואמר רב פפא")
        hypothesis = normalise("נוסף אמר רבה קרבן כש אמר ע ב אמר שבס הלכה יוחנן ואמר רב פפא")
        result = t.breakdown(reference, hypothesis)
        spoken_errors = sum(count for kind, count in result["counts"].items() if kind != t.EXTRA)
        self.assertEqual(result["correct"] + spoken_errors, result["words"])
        self.assertEqual(result["counts"][t.OTHER], 1)          # רבא / רבה
        self.assertEqual(result["counts"][t.MATRES], 1)         # קורבן / קרבן
        self.assertEqual(result["counts"][t.JOINING], 1)        # כשאמר / כש אמר
        self.assertEqual(result["counts"][t.ABBREVIATION], 1)   # עמוד / ע
        self.assertEqual(result["counts"][t.PREFIX], 1)         # ואמר / אמר
        self.assertEqual(result["counts"][t.ASHKENAZI], 1)      # שבת / שבס
        self.assertEqual(result["counts"][t.MISSING], 1)        # כרבי
        self.assertEqual(result["counts"][t.EXTRA], 1)          # נוסף
        self.assertEqual(result["fair_correct"], result["correct"] + 3)

    def test_correct_words_match_the_regular_ruler_exactly(self):
        """המספר הקובע לא משתנה: אותו יישור בדיוק כמו score_words של כלי השיעורים."""
        pairs = [
            ("אמר רבא הלכה כרבי יוחנן ואמר רב פפא", "אמר רבה הלכה כרבי יוחנן אמר רב פפא"),
            ("מתניתין יציאות השבת שתים שהן ארבע", "מתניתין יציאות שבת שתיים שהן ארבע בפנים"),
            ("", "משהו"),
            ("משהו", ""),
        ]
        for reference_text, hypothesis_text in pairs:
            reference, hypothesis = normalise(reference_text), normalise(hypothesis_text)
            with self.subTest(reference=reference_text):
                self.assertEqual(t.breakdown(reference, hypothesis)["correct"],
                                 score_words(reference, hypothesis)["correct"])

    def test_merge_adds_up(self):
        a = t.breakdown(["א", "ב"], ["א", "ג"])
        b = t.breakdown(["ד"], [])
        total = t.merge([a, b])
        self.assertEqual((total["words"], total["correct"]), (3, 1))
        self.assertEqual(total["counts"][t.MISSING], 1)

    def test_report_is_in_success_percentages(self):
        text = t.report(t.breakdown(normalise("קורבן אמר רבא"), normalise("קרבן אמר רבה")))
        self.assertIn("הסרגל הרגיל (הקובע): 33.33%", text)
        self.assertIn("הסרגל ההוגן (נכון + כתיב בלבד): 66.67%", text)


class QuoteZonesTest(unittest.TestCase):
    SOURCE = normalise("אמר רבא הלכה כרבי יוחנן ואמר רב פפא לא שנו אלא בשבת")

    def test_five_words_from_the_page_are_a_quote(self):
        reference = normalise("ובכן תראו אמר רבא הלכה כרבי יוחנן וזה מה שהוא אומר")
        inside = t.quote_positions(reference, self.SOURCE)
        self.assertEqual([word for word, flag in zip(reference, inside) if flag], normalise("אמר רבא הלכה כרבי יוחנן"))

    def test_four_words_are_not_enough(self):
        self.assertFalse(any(t.quote_positions(normalise("אמר רבא הלכה כרבי"), self.SOURCE)))

    def test_accuracy_is_split_between_quote_and_explanation(self):
        reference = normalise("ובכן תראו אמר רבא הלכה כרבי יוחנן וזה מה שהוא אומר")
        hypothesis = normalise("ובכן תראו אמר רבה הלכה כרבי יוחנן וזה מה שהוא אומר")
        result = t.zones(reference, hypothesis, self.SOURCE)
        self.assertEqual(result["quote"], {"words": 5, "correct": 4, "spelling": 0, "ashkenazi": 0})
        self.assertEqual(result["explanation"]["words"], 6)
        self.assertEqual(result["explanation"]["correct"], 6)

    def test_word_kinds_agree_with_the_breakdown(self):
        reference = normalise("אמר רבא קורבן הלכה כרבי יוחנן")
        hypothesis = normalise("אמר רבה קרבן הלכה יוחנן נוסף")
        kinds, _ = t.word_kinds(reference, hypothesis)
        result = t.breakdown(reference, hypothesis)
        self.assertEqual(kinds.count(t.CORRECT), result["correct"])
        self.assertEqual(len(kinds), len(reference))


class RunDirectoryTest(unittest.TestCase):
    def test_reads_saved_lessons_like_the_dashboard(self):
        with tempfile.TemporaryDirectory() as root:
            set_dir, run_dir = os.path.join(root, "set"), os.path.join(root, "run")
            os.makedirs(set_dir)
            os.makedirs(run_dir)
            json.dump([{"lesson": "a"}, {"lesson": "b"}], io.open(os.path.join(set_dir, "index.json"), "w", encoding="utf-8"))
            io.open(os.path.join(set_dir, "a.txt"), "w", encoding="utf-8").write("אמר רבא קורבן")
            io.open(os.path.join(set_dir, "b.txt"), "w", encoding="utf-8").write("שבת שלום")
            json.dump({"text": "אמר רבה קרבן"}, io.open(os.path.join(run_dir, "a.json"), "w", encoding="utf-8"))
            json.dump({"text": "שבס שלום"}, io.open(os.path.join(run_dir, "b.json"), "w", encoding="utf-8"))
            result = t.run_directory(run_dir, set_dir)
            self.assertEqual((result["words"], result["correct"]), (5, 2))
            self.assertEqual(result["counts"][t.MATRES], 1)
            self.assertEqual(result["counts"][t.ASHKENAZI], 1)
            self.assertEqual(result["counts"][t.OTHER], 1)
            self.assertEqual([row["lesson"] for row in result["lessons"]], ["a", "b"])
            self.assertNotIn("zones", result, "בלי נוסח הדף אין פיצול לציטוט")
            source_dir = os.path.join(root, "source")
            os.makedirs(source_dir)
            io.open(os.path.join(source_dir, "a.txt"), "w", encoding="utf-8").write("אמר רבא קורבן")
            with_source = t.run_directory(run_dir, set_dir, source_dir=source_dir)
            self.assertIn("zones", with_source)
            out = os.path.join(root, "out.json")
            self.assertEqual(t.main(["--run", run_dir, "--set", set_dir, "--json", out, "--source", source_dir]), 0)
            self.assertEqual(json.load(io.open(out, encoding="utf-8"))["words"], 5)


if __name__ == "__main__":
    unittest.main()


class MissingWordsTest(unittest.TestCase):
    """מילים חסרות: חורים מול מילים בודדות, ומאיפה הן נעלמו (נוסף 08.12.2026)."""

    def test_runs_of_missing_words_are_measured_by_length(self):
        reference = normalise("א ב ג ד ה ו ז ח ט י כ ל מ נ ס ע")
        hypothesis = normalise("א ג ד ה ט י כ ל מ נ ס ע")   # חסרות: ב (בודדת), ו ז ח (רצף של 3)
        kinds, _ = t.word_kinds(reference, hypothesis)
        profile = t.missing_profile(reference, kinds)
        self.assertEqual(profile["missing"], 4)
        self.assertEqual(profile["runs"]["1"], {"runs": 1, "words": 1})
        self.assertEqual(profile["runs"]["2-3"], {"runs": 1, "words": 3})
        self.assertEqual(profile["runs"]["11+"], {"runs": 0, "words": 0})

    def test_origin_separates_engine_losses_from_correction_deletions(self):
        reference = normalise("אמר רבי יוחנן הלכה כרבי מאיר בשבת ובחול")
        engine = normalise("אמר רבי יוחנן הלכה כרבי בשבת ובחול")        # המנוע איבד "מאיר"
        final = normalise("אמר יוחנן הלכה כרבי בשבת ובחול")             # התיקון מחק גם "רבי"
        origin = t.missing_origin(reference, engine, final)
        self.assertEqual(origin["engine_missing"], 1)
        self.assertEqual(origin["removed_by_correction"], 1)
        self.assertEqual(origin["removed_examples"], ["רבי"])

    def test_origin_counts_words_the_correction_restored(self):
        reference = normalise("אמר רבי יוחנן הלכה")
        origin = t.missing_origin(reference, normalise("אמר יוחנן הלכה"), reference)
        self.assertEqual(origin["restored_by_correction"], 1)
        self.assertEqual(origin["engine_missing"] + origin["removed_by_correction"], 0)

    def test_run_directory_reports_origin_with_an_engine_run(self):
        with tempfile.TemporaryDirectory() as root:
            set_dir, run_dir, engine_dir = (os.path.join(root, name) for name in ("set", "run", "engine"))
            for folder in (set_dir, run_dir, engine_dir):
                os.makedirs(folder)
            json.dump([{"lesson": "a"}], io.open(os.path.join(set_dir, "index.json"), "w", encoding="utf-8"))
            io.open(os.path.join(set_dir, "a.txt"), "w", encoding="utf-8").write("אמר רבי יוחנן הלכה כרבי מאיר")
            json.dump({"text": "אמר יוחנן הלכה כרבי"}, io.open(os.path.join(run_dir, "a.json"), "w", encoding="utf-8"))
            json.dump({"text": "אמר רבי יוחנן הלכה כרבי"}, io.open(os.path.join(engine_dir, "a.json"), "w", encoding="utf-8"))
            result = t.run_directory(run_dir, set_dir, engine_run_dir=engine_dir)
            self.assertEqual(result["missing_origin"]["engine_missing"], 1)
            self.assertEqual(result["missing_origin"]["removed_by_correction"], 1)
            text = t.report(result)
            self.assertIn("מאיפה נעלמו המילים החסרות", text)
            self.assertIn("בודדות או חורים", text)
