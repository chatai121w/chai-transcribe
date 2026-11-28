# -*- coding: utf-8 -*-
import unittest

from server.speaker_assign import (
    assign_speakers_by_word,
    count_speaker_changes,
    normalize_turns,
    speaker_for_span,
)


def words_of(text, start, step=0.4, length=0.3):
    """בונה מילים עם זמנים רצופים, מרווח קטן ביניהן."""
    out = []
    for i, token in enumerate(text.split()):
        out.append({"word": token, "start": round(start + i * step, 3), "end": round(start + i * step + length, 3)})
    return out


def segment(text, start, **kw):
    words = words_of(text, start, **kw)
    return {"text": text, "start": words[0]["start"], "end": words[-1]["end"], "words": words}


def turn(speaker, start, end):
    return {"speaker": speaker, "start": start, "end": end}


class AssignByWordTests(unittest.TestCase):
    def test_long_segment_with_two_speakers_is_split(self):
        """זה הבאג שתוקן: קטע ארוך אחד קיבל דובר אחד, אף שדיברו בו שניים."""
        seg = segment("שאלה ראשונה כאן. תשובה ארוכה של המרצה.", 0.0)
        # ארבע מילים ראשונות של א', השאר של ב'
        turns = [turn("A", 0.0, 1.55), turn("B", 1.55, 4.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([s["speaker"] for s in out], ["A", "B"])
        self.assertEqual(out[0]["text"], "שאלה ראשונה כאן.")
        self.assertEqual(out[1]["text"], "תשובה ארוכה של המרצה.")

    def test_every_word_is_kept_exactly_once(self):
        seg = segment("אחת שתיים שלוש. ארבע חמש שש. שבע שמונה תשע.", 0.0)
        turns = [turn("A", 0.0, 1.2), turn("B", 1.2, 2.4), turn("A", 2.4, 5.0)]
        out = assign_speakers_by_word([seg], turns)

        joined = " ".join(s["text"] for s in out)
        self.assertEqual(joined, seg["text"])
        self.assertEqual(sum(len(s["words"]) for s in out), len(seg["words"]))

    def test_segment_times_follow_their_words(self):
        seg = segment("ראשון שני. שלישי רביעי.", 10.0)
        turns = [turn("A", 9.0, 10.75), turn("B", 10.75, 13.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual(out[0]["start"], 10.0)
        self.assertEqual(out[0]["end"], 10.7)
        self.assertEqual(out[1]["start"], 10.8)

    def test_last_word_of_sentence_is_not_stolen_by_next_speaker(self):
        """המילה האחרונה במשפט חופפת קצת לדובר הבא — היא נשארת עם המשפט שלה."""
        seg = segment("זה משפט שלם ארוך. ועכשיו השני מדבר.", 0.0)
        # הדובר השני "מתחיל" מוקדם מדי, באמצע המילה "ארוך."
        turns = [turn("A", 0.0, 1.62), turn("B", 1.62, 4.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual(out[0]["speaker"], "A")
        self.assertEqual(out[0]["text"], "זה משפט שלם ארוך.")
        self.assertEqual(out[1]["speaker"], "B")

    def test_truly_mixed_phrase_stays_word_by_word(self):
        """משפטון בלי פיסוק שבאמת מתחלק חצי־חצי אינו נכפה על דובר אחד."""
        seg = segment("אחת שתיים שלוש ארבע חמש שש", 0.0)
        turns = [turn("A", 0.0, 1.15), turn("B", 1.15, 3.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([s["speaker"] for s in out], ["A", "B"])
        self.assertEqual(len(out[0]["words"]), 3)

    def test_orphan_word_between_same_speaker_returns_to_him(self):
        seg = segment("אחת שתיים שלוש ארבע חמש", 0.0)
        # מילה אחת באמצע "קפצה" לדובר אחר, בלי שום הפסקה
        turns = [turn("A", 0.0, 0.78), turn("B", 0.78, 1.12), turn("A", 1.12, 3.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([s["speaker"] for s in out], ["A"])

    def test_one_word_interjection_inside_another_speakers_talk_is_kept(self):
        """ "נכון," של דובר אחר באמצע דברי המרצה, בלי הפסקה — זה אדם אמיתי.

        כלל ישן ("מילה יתומה") החזיר מילה כזאת לדובר שמסביב. נמדד מול תנועת
        השפתיים: 0 מתוך 8 — טעה בכל פעם. הכלל הוסר, והבדיקה הזאת שומרת שלא יחזור.
        """
        seg = segment("זה הדין בבניין. נכון, וזה הדין באוהל.", 0.0)
        # "נכון," (1.2–1.5) נאמרת בידי ב', בין שני משפטים של א'
        turns = [turn("A", 0.0, 1.17), turn("B", 1.17, 1.55), turn("A", 1.55, 4.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([(s["speaker"], s["text"]) for s in out],
                         [("A", "זה הדין בבניין."), ("B", "נכון,"), ("A", "וזה הדין באוהל.")])

    def test_short_interjection_after_pause_is_kept(self):
        """ "כן" קצר של דובר אחר, אחרי הפסקה — זה אדם אמיתי, לא רעש."""
        first = segment("זה ההסבר שלי.", 0.0)
        yes = {"text": "כן.", "start": 3.0, "end": 3.3, "words": [{"word": "כן.", "start": 3.0, "end": 3.3}]}
        last = segment("אז ממשיכים הלאה.", 5.0)
        turns = [turn("A", 0.0, 2.0), turn("B", 2.9, 3.4), turn("A", 4.9, 7.0)]
        out = assign_speakers_by_word([first, yes, last], turns)

        self.assertEqual([s["speaker"] for s in out], ["A", "B", "A"])

    def test_word_outside_any_turn_takes_nearest_speaker(self):
        seg = segment("מילה בודדת", 20.0)
        turns = [turn("A", 0.0, 5.0), turn("B", 18.0, 19.5)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([s["speaker"] for s in out], ["B"])

    def test_original_segment_boundary_is_preserved(self):
        """שני קטעים מקוריים של אותו דובר אינם נדבקים לקטע ענק אחד."""
        a = segment("קטע ראשון שלם.", 0.0)
        b = segment("קטע שני שלם.", 2.0)
        out = assign_speakers_by_word([a, b], [turn("A", 0.0, 5.0)])

        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["text"], "קטע ראשון שלם.")

    def test_segment_without_words_is_assigned_as_a_whole(self):
        seg = {"text": "בלי זמני מילים", "start": 1.0, "end": 3.0, "words": []}
        out = assign_speakers_by_word([seg], [turn("A", 0.0, 1.5), turn("B", 1.5, 4.0)])

        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["speaker"], "B")
        self.assertEqual(out[0]["text"], "בלי זמני מילים")

    def test_no_turns_returns_segments_unchanged(self):
        seg = segment("שום דובר לא זוהה", 0.0)
        out = assign_speakers_by_word([seg], [])

        self.assertEqual(len(out), 1)
        self.assertNotIn("speaker", out[0])

    def test_zero_length_word_still_gets_a_speaker(self):
        seg = {"text": "אפס", "start": 2.0, "end": 2.0, "words": [{"word": "אפס", "start": 2.0, "end": 2.0}]}
        out = assign_speakers_by_word([seg], [turn("A", 0.0, 1.0), turn("B", 1.9, 3.0)])

        self.assertEqual(out[0]["speaker"], "B")

    def test_output_is_sorted_by_time(self):
        a = segment("ראשון כאן.", 5.0)
        b = segment("שני שם.", 0.0)
        out = assign_speakers_by_word([a, b], [turn("A", 0.0, 10.0)])

        self.assertEqual([s["start"] for s in out], [0.0, 5.0])

    def test_half_minute_block_becomes_a_real_dialogue(self):
        """המקרה מהשטח: גוש של חצי דקה עם ארבעה חילופי דיבור."""
        seg = segment(
            "מה הדין כאן? הדין הוא שאסור. ולמה אסור? כי זה יוצר חיבור. הבנתי תודה.",
            0.0, step=0.5, length=0.4,
        )
        turns = [
            turn("Q", 0.0, 1.45),    # מה הדין כאן?        (מילים 0.0–1.4)
            turn("T", 1.45, 2.95),   # הדין הוא שאסור.     (1.5–2.9)
            turn("Q", 2.95, 3.95),   # ולמה אסור?          (3.0–3.9)
            turn("T", 3.95, 5.95),   # כי זה יוצר חיבור.   (4.0–5.9)
            turn("Q", 5.95, 8.0),    # הבנתי תודה.         (6.0–6.9)
        ]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([s["speaker"] for s in out], ["Q", "T", "Q", "T", "Q"])
        self.assertEqual(count_speaker_changes(out), 4)
        self.assertEqual(out[1]["text"], "הדין הוא שאסור.")


class HelperTests(unittest.TestCase):
    def test_normalize_sorts_and_drops_empty_turns(self):
        turns = normalize_turns([turn("B", 5, 6), turn("A", 1, 2), turn("C", 3, 3)])
        self.assertEqual(turns, [(1.0, 2.0, "A"), (5.0, 6.0, "B")])

    def test_speaker_for_span_prefers_largest_overlap(self):
        turns = normalize_turns([turn("A", 0, 2), turn("B", 2, 10)])
        self.assertEqual(speaker_for_span(turns, 1.5, 4.0), "B")
        self.assertIsNone(speaker_for_span([], 0, 1))

    def test_count_speaker_changes(self):
        segs = [{"speaker": "A"}, {"speaker": "A"}, {"speaker": "B"}, {"speaker": "A"}]
        self.assertEqual(count_speaker_changes(segs), 2)
        self.assertEqual(count_speaker_changes([]), 0)



class SnapToPhraseTests(unittest.TestCase):
    """מילה או שתיים שנחתכו מהביטוי שלהן חוזרות אליו.

    הגבול בין שני דוברים מדויק עד עשיריות שנייה, ולכן הוא נופל לפעמים מילה
    אחת לפני או אחרי המקום הנכון. נמדד על שיעור אמיתי: 37 מתוך 206 חילופים.
    """

    def test_first_word_of_a_phrase_joins_the_rest_of_it(self):
        seg = segment("זה לא נכון. הרב אמר שאסור.", 0.0)
        # הגבול נפל מילה אחת מאוחר מדי: "הרב" נדבקה לדובר הקודם
        turns = [turn("A", 0.0, 1.55), turn("B", 1.55, 3.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([(s["speaker"], s["text"]) for s in out],
                         [("A", "זה לא נכון."), ("B", "הרב אמר שאסור.")])

    def test_last_word_of_a_phrase_joins_the_rest_of_it(self):
        seg = segment("לא מבין אותך. תסביר שוב.", 0.0)
        # הגבול נפל מילה אחת מוקדם מדי: "אותך." נדבקה לדובר הבא
        turns = [turn("A", 0.0, 0.75), turn("B", 0.75, 3.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([(s["speaker"], s["text"]) for s in out],
                         [("A", "לא מבין אותך."), ("B", "תסביר שוב.")])

    def test_two_single_words_go_to_the_more_certain_side(self):
        """ "יישר | כוח" — הצד שהשיוך שלו בטוח פחות מצטרף לצד הבטוח."""
        seg = segment("הכהן, יישר כוח, מורנו ורבנו.", 0.0)
        # "יישר" (0.4–0.7) חצויה: רובה אצל א', אבל בקושי. "כוח," כולה אצל ב'.
        turns = [turn("A", 0.0, 0.62), turn("B", 0.62, 3.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([(s["speaker"], s["text"]) for s in out],
                         [("A", "הכהן,"), ("B", "יישר כוח, מורנו ורבנו.")])

    def test_a_real_change_in_mid_sentence_is_kept(self):
        """כששני הצדדים ארוכים זה חילוף אמיתי, גם בלי פיסוק — לא נוגעים."""
        seg = segment("אני חושב שזה בכלל לא נכון.", 0.0)
        turns = [turn("A", 0.0, 1.15), turn("B", 1.15, 3.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([(s["speaker"], s["text"]) for s in out],
                         [("A", "אני חושב שזה"), ("B", "בכלל לא נכון.")])

    def test_a_short_word_after_a_pause_is_left_alone(self):
        """מילה קצרה שיש אחריה הפסקה היא כנראה אמירה נפרדת ("כן"), ולא שארית."""
        seg = segment("כן בוא נמשיך.", 0.0, step=0.6, length=0.3)   # הפסקה של 0.3 בין המילים
        turns = [turn("A", 0.0, 0.45), turn("B", 0.45, 3.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual([(s["speaker"], s["text"]) for s in out],
                         [("A", "כן"), ("B", "בוא נמשיך.")])

    def test_no_word_is_lost_or_duplicated(self):
        text = "זה לא נכון. הרב אמר שאסור. לא מבין אותך. תסביר שוב."
        seg = segment(text, 0.0)
        turns = [turn("A", 0.0, 1.55), turn("B", 1.55, 3.15), turn("A", 3.15, 6.0)]
        out = assign_speakers_by_word([seg], turns)

        self.assertEqual(" ".join(s["text"] for s in out), text)


if __name__ == "__main__":
    unittest.main()
