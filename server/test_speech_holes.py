# -*- coding: utf-8 -*-
import unittest

from server.speech_holes import (
    MAX_CLIP_SEC,
    PAD_SEC,
    clean_recovered_words,
    collapse_leftover_loops,
    collapse_loops,
    drop_stuck_words,
    find_repetition_loops,
    may_need_repair,
    find_sparse_regions,
    looks_trustworthy,
    plan_clips,
    repair_sparse_speech,
    speech_spans,
)


def word(text, start, end):
    return {"word": text, "start": round(start, 2), "end": round(end, 2)}


def talk(start, end, prefix="מילה"):
    """דיבור רגיל: שתי מילים בשנייה, לאורך כל הטווח."""
    words = []
    t, n = start, 0
    while t + 0.4 <= end:
        words.append(word(f"{prefix}{n}", t, t + 0.4))
        t += 0.5
        n += 1
    return {"text": " ".join(w["word"] for w in words), "start": words[0]["start"],
            "end": words[-1]["end"], "words": words}


def turn(speaker, start, end):
    return {"speaker": speaker, "start": start, "end": end}


class FindSparseRegionsTests(unittest.TestCase):
    """אזור דליל = מדברים שם, ויש הרבה פחות מילים ממה שדיבור מייצר."""

    def test_normally_transcribed_speech_is_not_sparse(self):
        self.assertEqual(find_sparse_regions([talk(0, 60)], [turn("A", 0, 60)]), [])

    def test_speech_without_words_is_found(self):
        segments = [talk(0, 10), talk(30, 40)]
        regions = find_sparse_regions(segments, [turn("A", 0, 10), turn("B", 12, 28), turn("A", 30, 40)])
        self.assertEqual(len(regions), 1)
        self.assertLess(regions[0][0], 14)
        self.assertGreater(regions[0][1], 26)

    def test_a_few_words_stretched_over_the_gap_do_not_hide_it(self):
        """המקרה שנמדד: בדקה 5 נשארו 4 מילים על פני 20 שניות דיבור, מילה כל כמה שניות.
        חיפוש של "אין אף מילה" לא מצא את זה; חיפוש לפי צפיפות מוצא."""
        stretched = {"text": "הרב אני לא ידעתי", "start": 12.0, "end": 28.0,
                     "words": [word("הרב", 13, 13.5), word("אני", 17, 17.4),
                               word("לא", 21, 21.3), word("ידעתי", 25, 25.6)]}
        segments = [talk(0, 10), stretched, talk(30, 40)]
        regions = find_sparse_regions(segments, [turn("A", 0, 40)])
        self.assertEqual(len(regions), 1)
        self.assertLess(regions[0][0], 14)
        self.assertGreater(regions[0][1], 26)

    def test_a_stuck_word_stretched_over_half_a_minute_does_not_hide_it(self):
        stuck = {"text": "טוטוטוטוטוטו", "start": 10.0, "end": 40.0, "words": [word("טוטוטוטוטוטו", 10.0, 40.0)]}
        regions = find_sparse_regions([talk(0, 10), stuck, talk(40, 50)], [turn("A", 0, 50)])
        self.assertEqual(len(regions), 1)
        self.assertGreater(regions[0][1] - regions[0][0], 20)

    def test_a_short_pause_is_not_a_region(self):
        """שתיים-שלוש שניות בלי מילים הן נשימה, צחוק או "אה" — לא אובדן."""
        segments = [talk(0, 10), talk(13, 23)]
        self.assertEqual(find_sparse_regions(segments, [turn("A", 0, 23)]), [])

    def test_silence_is_not_a_region(self):
        segments = [talk(0, 10), talk(60, 70)]
        self.assertEqual(find_sparse_regions(segments, [turn("A", 0, 10), turn("A", 60, 70)]), [])

    def test_no_speakers_means_nothing_to_check(self):
        self.assertEqual(find_sparse_regions([talk(0, 10)], []), [])

    def test_segment_without_word_times_is_left_alone(self):
        """בלי זמני מילים אי אפשר למדוד צפיפות, אז לא נוגעים."""
        opaque = {"text": "קטע ארוך בלי זמני מילים", "start": 0.0, "end": 30.0, "words": []}
        self.assertEqual(find_sparse_regions([opaque], [turn("A", 0, 30)]), [])

    def test_overlapping_speakers_count_once(self):
        self.assertEqual(speech_spans([turn("A", 0.0, 5.0), turn("B", 3.0, 8.0)]), [(0.0, 8.0)])


class PlanClipsTests(unittest.TestCase):
    def test_each_region_gets_margins(self):
        self.assertEqual(plan_clips([(10.0, 15.0)]), [((10.0, 15.0), (10.0 - PAD_SEC, 15.0 + PAD_SEC))])

    def test_clip_stays_inside_the_recording(self):
        plan = plan_clips([(0.2, 5.0), (95.0, 99.8)], duration=100.0)
        self.assertEqual(plan[0][1][0], 0.0)
        self.assertEqual(plan[-1][1][1], 100.0)

    def test_a_long_region_is_split_without_gaps(self):
        plan = plan_clips([(0.0, 70.0)])
        self.assertGreater(len(plan), 2)
        self.assertTrue(all(clip[1] - clip[0] <= MAX_CLIP_SEC + 0.001 for _, clip in plan))
        self.assertEqual(plan[0][0][0], 0.0)
        self.assertEqual(plan[-1][0][1], 70.0)
        for (first, _), (second, _) in zip(plan, plan[1:]):
            self.assertAlmostEqual(first[1], second[0])

    def test_a_long_region_is_split_into_equal_parts_without_a_short_tail(self):
        """27 שניות = שני חלקים של 13.5, ולא 25 ועוד זנב של 2 שמתומלל רע לבדו."""
        plan = plan_clips([(303.0, 330.0)])
        self.assertEqual(len(plan), 2)
        lengths = [region[1] - region[0] for region, _ in plan]
        self.assertAlmostEqual(lengths[0], 13.5)
        self.assertAlmostEqual(lengths[1], 13.5)
        self.assertEqual(plan[-1][0][1], 330.0)


class TrustTests(unittest.TestCase):
    """לא מקבלים המצאה של המנוע על רעש בתור "דיבור שהושלם"."""

    def test_normal_segment_is_accepted(self):
        self.assertTrue(looks_trustworthy({"text": "עומדים ביחד", "avg_logprob": -0.4,
                                           "no_speech_prob": 0.1, "compression_ratio": 1.2}))

    def test_low_confidence_is_rejected(self):
        self.assertFalse(looks_trustworthy({"text": "משהו", "avg_logprob": -1.4}))

    def test_probable_silence_is_rejected(self):
        self.assertFalse(looks_trustworthy({"text": "תודה רבה", "avg_logprob": -0.5, "no_speech_prob": 0.9}))

    def test_repetitive_text_is_rejected(self):
        self.assertFalse(looks_trustworthy({"text": "כן כן כן", "compression_ratio": 3.4}))
        self.assertFalse(looks_trustworthy({"text": "טוטוטוטוטוטוטו"}))

    def test_empty_text_is_rejected(self):
        self.assertFalse(looks_trustworthy({"text": "  "}))


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.stretched = {"text": "הרב ידעתי", "start": 12.0, "end": 28.0,
                          "words": [word("הרב", 14, 14.5), word("ידעתי", 24, 24.6)]}
        self.segments = [talk(0, 10, "לפני"), self.stretched, talk(30, 40, "אחרי")]
        self.turns = [turn("A", 0, 10), turn("B", 12, 28), turn("A", 30, 40)]

    def fresh(self, start=12.5, end=27.5):
        seg = talk(start, end, "חדש")
        seg["avg_logprob"] = -0.3
        return seg

    def test_missing_speech_replaces_the_few_stretched_words(self):
        asked = []

        def transcribe_clip(start, end):
            asked.append((start, end))
            return [self.fresh()]

        out, report = repair_sparse_speech(self.segments, self.turns, transcribe_clip, duration=40.0)

        self.assertEqual(len(asked), 1)
        self.assertLessEqual(asked[0][0], 12.0)
        self.assertGreaterEqual(asked[0][1], 28.0)
        text = " ".join(s["text"] for s in out)
        self.assertIn("חדש0", text)
        self.assertNotIn("ידעתי", text, "המילים המתוחות הוחלפו ולא נשארו לצד החדשות")
        self.assertEqual(report["repaired_regions"], 1)
        self.assertEqual(report["words_before"], 2)
        self.assertGreater(report["words_after"], 20)
        self.assertTrue(any(s.get("recovered") for s in out))

    def test_words_before_and_after_the_region_are_kept_in_order(self):
        out, _ = repair_sparse_speech(self.segments, self.turns, lambda a, b: [self.fresh()], duration=40.0)
        words = [w["word"] for s in out for w in s["words"]]
        self.assertEqual(words[0], "לפני0")
        self.assertEqual(words[-1], self.segments[-1]["words"][-1]["word"])
        starts = [w["start"] for s in out for w in s["words"]]
        self.assertEqual(starts, sorted(starts))
        self.assertEqual(len([w for w in words if w.startswith("לפני")]), 20)
        self.assertEqual(len([w for w in words if w.startswith("אחרי")]), 20)

    def test_a_word_repeated_at_the_seam_is_not_doubled(self):
        """הקטע החדש רחב מהאזור, ולכן המילה האחרונה שלפניו עלולה לחזור בתחילתו."""
        last_before = self.segments[0]["words"][-1]["word"]
        fresh = self.fresh()
        fresh["words"] = [word(last_before, 12.1, 12.4)] + fresh["words"]

        out, _ = repair_sparse_speech(self.segments, self.turns, lambda a, b: [fresh], duration=40.0)
        words = [w["word"] for s in out for w in s["words"]]
        self.assertEqual(words.count(last_before), 1)

    def test_a_new_result_that_is_not_clearly_richer_is_ignored(self):
        def transcribe_clip(start, end):
            return [{"text": "הרב אני ידעתי", "start": 14.0, "end": 25.0, "avg_logprob": -0.3,
                     "words": [word("הרב", 14, 14.5), word("אני", 18, 18.4), word("ידעתי", 24, 24.6)]}]

        out, report = repair_sparse_speech(self.segments, self.turns, transcribe_clip, duration=40.0)
        self.assertEqual(out, self.segments)
        self.assertEqual(report["regions"], 1)
        self.assertEqual(report["repaired_regions"], 0)

    def test_an_untrustworthy_result_is_ignored(self):
        bad = self.fresh()
        bad["avg_logprob"] = -1.7
        out, report = repair_sparse_speech(self.segments, self.turns, lambda a, b: [bad], duration=40.0)
        self.assertEqual(out, self.segments)
        self.assertEqual(report["repaired_regions"], 0)

    def test_a_failing_clip_leaves_the_transcript_untouched(self):
        def transcribe_clip(start, end):
            raise RuntimeError("out of memory")

        out, report = repair_sparse_speech(self.segments, self.turns, transcribe_clip, duration=40.0)
        self.assertEqual(out, self.segments)
        self.assertGreaterEqual(report["failed_clips"], 1)

    def test_a_second_try_with_wider_margins_can_succeed(self):
        """בקטע קשה, יותר הקשר עוזר למנוע. נמדד בדקה 13 של השיעור."""
        asked = []

        def transcribe_clip(start, end):
            asked.append((start, end))
            if len(asked) == 1:
                return []                      # הניסיון הראשון לא החזיר כלום
            return [self.fresh()]

        out, report = repair_sparse_speech(self.segments, self.turns, transcribe_clip, duration=40.0)
        self.assertEqual(len(asked), 2)
        self.assertLess(asked[1][0], asked[0][0])
        self.assertGreater(asked[1][1], asked[0][1])
        self.assertEqual(report["repaired_regions"], 1)

    def test_naturally_repetitive_speech_is_accepted(self):
        """ "הוא לא יודע, הוא לא עובר איסור" פעמיים — נמדד יחס דחיסה 2.38, וזה דיבור אמיתי."""
        fresh = self.fresh()
        fresh["compression_ratio"] = 2.6
        out, report = repair_sparse_speech(self.segments, self.turns, lambda a, b: [fresh], duration=40.0)
        self.assertEqual(report["repaired_regions"], 1)

    def test_nothing_sparse_means_no_work(self):
        def transcribe_clip(start, end):
            raise AssertionError("אין מה להשלים — לא אמורים לתמלל שוב")

        segments = [talk(0, 30)]
        out, report = repair_sparse_speech(segments, [turn("A", 0, 30)], transcribe_clip)
        self.assertEqual(out, segments)
        self.assertEqual(report["regions"], 0)

    def test_original_segments_are_not_modified(self):
        before = [dict(s, words=list(s["words"])) for s in self.segments]
        repair_sparse_speech(self.segments, self.turns, lambda a, b: [self.fresh()], duration=40.0)
        self.assertEqual([s["text"] for s in self.segments], [s["text"] for s in before])
        self.assertEqual([len(s["words"]) for s in self.segments], [len(s["words"]) for s in before])

    def test_a_segment_cut_in_the_middle_is_split_in_two(self):
        """קטע אחד ארוך שהאמצע שלו דליל: ההתחלה והסוף נשארים, האמצע מוחלף."""
        dense_start, dense_end = talk(0, 10, "התחלה"), talk(30, 40, "סוף")
        one = {"text": "", "start": 0.0, "end": 40.0,
               "words": dense_start["words"] + [word("תקוע", 20, 20.5)] + dense_end["words"]}
        out, report = repair_sparse_speech([one], [turn("A", 0, 40)], lambda a, b: [self.fresh(11.0, 29.0)],
                                           duration=40.0)
        self.assertEqual(report["repaired_regions"], 1)
        texts = [s["text"] for s in out]
        self.assertTrue(texts[0].startswith("התחלה0"))
        self.assertTrue(texts[-1].endswith(dense_end["words"][-1]["word"]))
        self.assertNotIn("תקוע", " ".join(texts))



def stuck(start, token="לא,", times=30, step=0.3):
    words = [word(token, start + i * step, start + i * step + 0.25) for i in range(times)]
    return {"text": " ".join(w["word"] for w in words), "start": words[0]["start"],
            "end": words[-1]["end"], "words": words}


class RepetitionLoopTests(unittest.TestCase):
    """המנוע "נתקע" וכותב אותה מילה שוב ושוב. נמדד: "לא, לא, לא..." 85 פעמים."""

    def test_a_word_repeated_many_times_is_a_loop(self):
        loops = find_repetition_loops([talk(0, 10), stuck(10.0), talk(20, 30)])
        self.assertEqual(len(loops), 1)
        self.assertAlmostEqual(loops[0][0], 10.0)
        self.assertGreater(loops[0][1], 18.0)

    def test_a_repeated_phrase_is_a_loop(self):
        words = []
        for i in range(5):
            words += [word("הוא", 10 + i, 10.2 + i), word("אמר", 10.3 + i, 10.5 + i), word("לי,", 10.6 + i, 10.8 + i)]
        loops = find_repetition_loops([{"text": "", "start": 10.0, "end": 15.0, "words": words}])
        self.assertEqual(len(loops), 1)

    def test_natural_repetition_is_not_a_loop(self):
        """אנשים באמת אומרים "לא, לא, לא" ו"אין, אין, אין, אין, אין מצב"."""
        natural = {"text": "", "start": 0.0, "end": 6.0, "words": [
            word("לא,", 0, 0.2), word("לא,", 0.3, 0.5), word("לא,", 0.6, 0.8),
            word("אין,", 1, 1.2), word("אין,", 1.3, 1.5), word("אין,", 1.6, 1.8),
            word("אין,", 1.9, 2.1), word("אין", 2.2, 2.4), word("מצב", 2.5, 2.8),
            word("הוא", 3, 3.2), word("אמר", 3.3, 3.5), word("לי,", 3.6, 3.8),
            word("הוא", 4, 4.2), word("אמר", 4.3, 4.5), word("לי", 4.6, 4.8)]}
        self.assertEqual(find_repetition_loops([natural]), [])

    def test_collapse_keeps_only_the_first_repeats(self):
        words = stuck(0.0, times=30)["words"] + [word("סוף", 20, 20.3)]
        kept = collapse_loops(words)
        self.assertEqual([w["word"] for w in kept], ["לא,", "לא,", "סוף"])

    def test_a_loop_is_replaced_by_a_clean_retranscription(self):
        segments = [talk(0, 10, "לפני"), stuck(10.0), talk(20, 30, "אחרי")]
        turns = [turn("A", 0, 30)]

        def transcribe_clip(start, end):
            seg = talk(10.2, 19.0, "נקי")
            seg["avg_logprob"] = -0.3
            return [seg]

        out, report = repair_sparse_speech(segments, turns, transcribe_clip, duration=30.0)
        words = [w["word"] for s in out for w in s["words"]]
        self.assertEqual(report["loops"], 1)
        self.assertEqual(report["loops_fixed"], 1)
        self.assertNotIn("לא,", words)
        self.assertIn("נקי0", words)
        self.assertEqual(find_repetition_loops(out), [])

    def test_when_the_retry_also_loops_the_repeats_are_cut(self):
        segments = [talk(0, 10, "לפני"), stuck(10.0), talk(20, 30, "אחרי")]

        def transcribe_clip(start, end):
            again = stuck(10.0)
            again["avg_logprob"] = -0.3
            return [again]

        out, report = repair_sparse_speech(segments, [turn("A", 0, 30)], transcribe_clip, duration=30.0)
        words = [w["word"] for s in out for w in s["words"]]
        self.assertEqual(report["loops_fixed"], 1)
        self.assertEqual(words.count("לא,"), 2)
        self.assertEqual(words[0], "לפני0")
        self.assertTrue(words[-1].startswith("אחרי"))

    def test_when_the_retry_fails_the_repeats_are_still_cut(self):
        segments = [talk(0, 10, "לפני"), stuck(10.0), talk(20, 30, "אחרי")]

        def transcribe_clip(start, end):
            raise RuntimeError("out of memory")

        out, report = repair_sparse_speech(segments, [turn("A", 0, 30)], transcribe_clip, duration=30.0)
        words = [w["word"] for s in out for w in s["words"]]
        self.assertEqual(words.count("לא,"), 2)
        self.assertGreaterEqual(report["failed_clips"], 1)



class CompressedLoopTests(unittest.TestCase):
    """רצף תקוע שהזמנים שלו דחוסים: קצר מכדי לתמלל מחדש, ולכן נשאר בתמלול (נמדד 09.12.2026)."""

    @staticmethod
    def _lesson(loop_seconds, repeats=28):
        loop = []
        for n in range(repeats * 2):
            t = 20.0 + loop_seconds * n / (repeats * 2)
            loop.append(word("תנא" if n % 2 == 0 else "קמא,", t, t + loop_seconds / (repeats * 2)))
        stuck = {"text": " ".join(w["word"] for w in loop), "start": loop[0]["start"], "end": loop[-1]["end"],
                 "words": loop, "speaker": "A"}
        return [talk(0, 20), stuck, talk(21, 40, prefix="סוף")]

    def test_a_loop_squeezed_into_a_fraction_of_a_second_is_cut(self):
        calls = []
        out, report = repair_sparse_speech(self._lesson(0.2), [turn("A", 0, 40)],
                                           lambda a, b: calls.append((a, b)) or [], duration=40.0)
        words = [w["word"] for s in out for w in s["words"]]
        self.assertEqual(report["loops"], 1)
        self.assertEqual(report["loops_fixed"], 1)
        self.assertEqual(sum(w.startswith(("תנא", "קמא")) for w in words), 4)      # נשארו שתי חזרות
        self.assertEqual(calls, [])                                                # אין מה לתמלל מחדש בחמישית שנייה
        self.assertIn("מילה0", words)
        self.assertIn("סוף0", words)

    def test_the_cut_keeps_segment_fields_and_rebuilds_the_text(self):
        out, fixed = collapse_leftover_loops(self._lesson(0.2))
        self.assertEqual(fixed, 1)
        stuck = [s for s in out if s.get("speaker") == "A"][0]
        self.assertEqual(stuck["text"].split(), ["תנא", "קמא,", "תנא", "קמא,"])
        self.assertEqual(len(stuck["words"]), 4)

    def test_a_transcript_without_loops_is_returned_untouched(self):
        segments = [talk(0, 20), talk(21, 40, prefix="סוף")]
        out, fixed = collapse_leftover_loops(segments)
        self.assertEqual(fixed, 0)
        self.assertIs(out, segments)

    def test_natural_short_repetition_is_left_alone(self):
        segments = [talk(0, 10)]
        segments[0]["words"][3:6] = [word("כן", 1.5, 1.6), word("כן", 1.6, 1.7), word("כן", 1.7, 1.8)]
        out, fixed = collapse_leftover_loops(segments)
        self.assertEqual(fixed, 0)
        self.assertEqual(sum(w["word"] == "כן" for s in out for w in s["words"]), 3)


class StuckWordTests(unittest.TestCase):
    """מילה אחת שהיא הברה חוזרת ("טוטוטוטו"), שהמנוע מתח על חצי דקה."""

    def test_stuck_word_is_removed_and_normal_words_stay(self):
        seg = {"text": "", "start": 0.0, "end": 40.0, "speaker": "A",
               "words": [word("שלום", 0, 0.4), word("טוטוטוטוטוטוטוטו", 1, 31), word("להתראות", 32, 32.6)]}
        out, removed = drop_stuck_words([seg])
        self.assertEqual(removed, 1)
        self.assertEqual([w["word"] for w in out[0]["words"]], ["שלום", "להתראות"])
        self.assertEqual(out[0]["speaker"], "A")

    def test_nothing_stuck_returns_the_same_segments(self):
        segments = [talk(0, 5)]
        out, removed = drop_stuck_words(segments)
        self.assertEqual(removed, 0)
        self.assertIs(out[0], segments[0])

    def test_the_half_minute_it_swallowed_is_retranscribed(self):
        """בהרצה הידנית: מילה תקועה אחת בלעה חצי דקה של דיבור בדקה 13."""
        swallowed = {"text": "", "start": 10.0, "end": 40.0, "words": [word("טוטוטוטוטוטוטוטו", 10.0, 40.0)]}
        segments = [talk(0, 10, "לפני"), swallowed, talk(40, 50, "אחרי")]

        def transcribe_clip(start, end):
            seg = talk(10.5, 39.5, "חדש")
            seg["avg_logprob"] = -0.3
            return [seg]

        out, report = repair_sparse_speech(segments, [turn("A", 0, 50)], transcribe_clip, duration=50.0)
        words = [w["word"] for s in out for w in s["words"]]
        self.assertEqual(report["stuck_removed"], 1)
        self.assertGreaterEqual(report["repaired_regions"], 1)
        self.assertNotIn("טוטוטוטוטוטוטוטו", words)
        self.assertGreater(len([w for w in words if w.startswith("חדש")]), 40)



class PrecheckTests(unittest.TestCase):
    """הבדיקה המקדימה הזולה. היא רק חוסכת זמן — אסור לה לפספס משהו שהבדיקה המלאה מוצאת."""

    def test_dense_speech_needs_no_check(self):
        self.assertFalse(may_need_repair([talk(0, 60)], 60.0))

    def test_a_long_gap_needs_a_check(self):
        self.assertTrue(may_need_repair([talk(0, 10), talk(30, 40)], 40.0))

    def test_a_few_stretched_words_need_a_check(self):
        stretched = {"text": "", "start": 12.0, "end": 28.0,
                     "words": [word("הרב", 13, 13.5), word("אני", 17, 17.4), word("לא", 21, 21.3)]}
        self.assertTrue(may_need_repair([talk(0, 10), stretched, talk(30, 40)], 40.0))

    def test_a_loop_or_a_stuck_word_needs_a_check(self):
        self.assertTrue(may_need_repair([talk(0, 10), stuck(10.0), talk(19, 30)], 30.0))
        stuck_word = {"text": "", "start": 0.0, "end": 5.0, "words": [word("טוטוטוטוטוטוטוטו", 0.0, 5.0)]}
        self.assertTrue(may_need_repair([stuck_word], 5.0))

    def test_silence_at_the_end_of_the_recording_needs_a_check(self):
        """אחרי המילה האחרונה אולי עוד מדברים — רק הבדיקה המלאה יודעת."""
        self.assertTrue(may_need_repair([talk(0, 10)], 40.0))

    def test_no_words_at_all_means_nothing_to_repair(self):
        self.assertFalse(may_need_repair([], 30.0))

    def test_precheck_never_misses_what_the_full_check_finds(self):
        """בכל מצב שבו הבדיקה המלאה מוצאת אזור דליל, גם המקדימה אומרת "לבדוק"."""
        cases = [
            ([talk(0, 10), talk(30, 40)], [turn("A", 0, 10), turn("B", 12, 28), turn("A", 30, 40)], 40.0),
            ([talk(0, 10), talk(17, 27)], [turn("A", 0, 27)], 27.0),
            ([talk(5, 15)], [turn("A", 0, 15)], 15.0),
            ([talk(0, 10)], [turn("A", 0, 20)], 20.0),
        ]
        for segments, turns, duration in cases:
            if find_sparse_regions(segments, turns):
                self.assertTrue(may_need_repair(segments, duration), (segments[0]["start"], duration))

    def test_precheck_agrees_with_the_full_check_on_many_random_recordings(self):
        """אלף הקלטות אקראיות: בכל פעם שהבדיקה המלאה מוצאת אזור דליל, המקדימה חייבת לומר "לבדוק"."""
        import random
        rng = random.Random(20261129)
        found = 0
        for _ in range(1000):
            segments, turns, t = [], [], rng.uniform(0, 3)
            for _ in range(rng.randint(1, 6)):
                length = rng.uniform(2, 20)
                turns.append(turn("A", t, t + length))
                if rng.random() < 0.7:                      # דיבור שתומלל
                    segments.append(talk(t, t + length))
                elif rng.random() < 0.5:                    # דיבור שנשארו ממנו מילים בודדות
                    words = [word("מילה", t + k * rng.uniform(2.5, 5), t + k * 4 + 0.4)
                             for k in range(int(length // 4) + 1)]
                    words = sorted((w for w in words if w["start"] < t + length), key=lambda w: w["start"])
                    if words:
                        segments.append({"text": "", "start": words[0]["start"], "end": words[-1]["end"], "words": words})
                t += length + rng.uniform(0, 4)
            if not segments:
                continue
            segments.sort(key=lambda seg: seg["start"])
            if find_sparse_regions(segments, turns):
                found += 1
                self.assertTrue(may_need_repair(segments, t))
        self.assertGreater(found, 100, "הבדיקה חייבת לכלול הרבה מקרים שבהם באמת יש אזור דליל")



class CleanRecoveredWordsTests(unittest.TestCase):
    """בקטע קצר המנוע כותב לפעמים בסגנון כתוביות: תווי כיוון ומקפי דו-שיח."""

    def test_invisible_direction_marks_are_removed(self):
        out = clean_recovered_words([word("\u202bהאוהל", 0, 0.4), word("מחבר\u200f", 0.5, 0.9)])
        self.assertEqual([w["word"] for w in out], ["האוהל", "מחבר"])

    def test_dialogue_dash_before_a_word_is_removed(self):
        out = clean_recovered_words([word("-שלום", 0, 0.4), word("\u202b -עומדים", 0.5, 0.9), word("–נו?", 1, 1.2)])
        self.assertEqual([w["word"] for w in out], ["שלום", "עומדים", "נו?"])

    def test_a_lone_dash_or_an_empty_token_is_dropped(self):
        out = clean_recovered_words([word("-", 0, 0.1), word("\u202b", 0.2, 0.3), word("כן", 0.4, 0.6)])
        self.assertEqual([w["word"] for w in out], ["כן"])

    def test_a_dash_inside_a_word_is_kept(self):
        out = clean_recovered_words([word("תל-אביב", 0, 0.5), word("בר-אילן.", 0.6, 1.0)])
        self.assertEqual([w["word"] for w in out], ["תל-אביב", "בר-אילן."])

    def test_times_are_kept_and_clean_words_are_not_copied(self):
        clean = word("רגיל", 1.0, 1.4)
        dirty = word("\u202bמסומן", 2.0, 2.5)
        out = clean_recovered_words([clean, dirty])
        self.assertIs(out[0], clean)
        self.assertEqual((out[1]["start"], out[1]["end"]), (2.0, 2.5))

    def test_recovered_text_reaches_the_transcript_clean(self):
        segments = [talk(0, 10, "לפני"), talk(30, 40, "אחרי")]
        fresh = talk(12.5, 27.5, "חדש")
        fresh["words"][0] = word("\u202b -חדש0", 12.5, 12.9)
        fresh["avg_logprob"] = -0.3
        out, report = repair_sparse_speech(segments, [turn("A", 0, 40)], lambda a, b: [fresh], duration=40.0)
        text = " ".join(s["text"] for s in out)
        self.assertEqual(report["repaired_regions"], 1)
        self.assertIn("חדש0", text)
        self.assertNotIn("\u202b", text)
        self.assertNotIn("-חדש0", text)


if __name__ == "__main__":
    unittest.main()
