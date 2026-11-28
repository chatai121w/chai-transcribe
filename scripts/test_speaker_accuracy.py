# -*- coding: utf-8 -*-
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from speaker_accuracy import clean_name, score  # noqa: E402

PROTOCOL = [
    {"speaker": 'היו"ר דנה לוי', "text": "אני פותחת את הישיבה של הוועדה היום בנושא החינוך"},
    {"speaker": "יוסי כהן (סיעה)", "text": "תודה רבה אני רוצה להציג את הנתונים של השנה האחרונה"},
    {"speaker": 'היו"ר דנה לוי', "text": "בבקשה תמשיך אנחנו מקשיבים לכל מה שיש לך לומר"},
]


def spoken(assignments):
    """בונה רשימת (מילה, דובר) מתוך הפרוטוקול, לפי פונקציה שקובעת דובר לכל שורה."""
    out = []
    for index, row in enumerate(PROTOCOL):
        for position, token in enumerate(row["text"].split()):
            out.append((token, assignments(index, position)))
    return out


class SpeakerAccuracyTests(unittest.TestCase):
    def test_perfect_assignment_scores_one_hundred(self):
        result = score(spoken(lambda row, _pos: "A" if row != 1 else "B"), PROTOCOL)
        self.assertEqual(result["accuracy"], 100.0)
        self.assertEqual(result["found_speakers"], 2)
        self.assertEqual(result["switches"], 2)

    def test_the_names_the_system_gives_do_not_matter(self):
        result = score(spoken(lambda row, _pos: "דובר 7" if row != 1 else "דובר 3"), PROTOCOL)
        self.assertEqual(result["accuracy"], 100.0)

    def test_everything_given_to_one_speaker_is_caught(self):
        """הבדיקה מסוגלת להיכשל: מערכת שלא מבדילה בין דוברים מקבלת ציון נמוך."""
        result = score(spoken(lambda _row, _pos: "A"), PROTOCOL)
        self.assertLess(result["accuracy"], 70.0)
        self.assertEqual(result["found_speakers"], 1)

    def test_words_moved_to_the_wrong_speaker_lower_the_score(self):
        # שתי המילים הראשונות של הדובר השני נדבקו לדובר הראשון
        result = score(spoken(lambda row, pos: "B" if row == 1 and pos >= 2 else "A"), PROTOCOL)
        total = sum(len(row["text"].split()) for row in PROTOCOL)
        self.assertEqual(result["correct"], total - 2)

    def test_one_person_split_in_two_has_high_purity_but_lower_accuracy(self):
        """פיצול אדם אחד לשני דוברים: כל דובר "טהור", אבל רק אחד מהם נספר כנכון."""
        result = score(spoken(lambda row, _pos: {0: "A", 1: "B", 2: "C"}[row]), PROTOCOL)
        self.assertEqual(result["purity"], 100.0)
        self.assertLess(result["accuracy"], 100.0)

    def test_transcription_errors_are_skipped_not_counted_as_speaker_errors(self):
        words = spoken(lambda row, _pos: "A" if row != 1 else "B")
        words[3] = ("בלבלה", words[3][1])          # מילה שתומללה לא נכון
        result = score(words, PROTOCOL)
        self.assertEqual(result["accuracy"], 100.0)
        self.assertEqual(result["aligned"], len(words) - 1)

    def test_titles_and_party_names_do_not_split_a_person(self):
        self.assertEqual(clean_name('היו"ר דנה לוי'), "דנה לוי")
        self.assertEqual(clean_name("יוסי כהן (סיעה)"), "יוסי כהן")


if __name__ == "__main__":
    unittest.main()
