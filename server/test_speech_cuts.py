# -*- coding: utf-8 -*-
"""בדיקות לחיתוך הקלטה לקטעים בלי לזרוק דבר (speech_cuts.py), ולשדה vad_cut_only."""
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from speech_cuts import cut_points  # noqa: E402
import transcribe_server as server  # noqa: E402
from transcribe_settings import TranscribeSettings, build_transcribe_kwargs  # noqa: E402

SR = 16000


def tone(seconds, amplitude=0.1):
    t = np.arange(int(seconds * SR)) / SR
    return (amplitude * np.sin(2 * np.pi * 220 * t)).astype("float32")


def silence(seconds):
    return np.zeros(int(seconds * SR), dtype="float32")


def test_clips_cover_the_whole_recording_with_no_gap_and_no_overlap():
    audio = np.concatenate([tone(95.0)])
    clips = cut_points(audio, SR)
    assert clips[0]["start"] == 0.0 and clips[-1]["end"] == pytest.approx(95.0, abs=0.01)
    for before, after in zip(clips, clips[1:]):
        assert before["end"] == after["start"]                    # שום דבר לא נזרק, ושום דבר לא פעמיים
    assert all(clip["end"] - clip["start"] <= 28.0 + 0.2 for clip in clips)
    assert all(clip["end"] - clip["start"] >= 20.0 - 0.2 for clip in clips[:-1])


def test_the_cut_lands_in_the_pause_and_not_inside_speech():
    # דיבור 22 שניות, הפסקה של שנייה, דיבור 30 שניות: החיתוך צריך ליפול בתוך ההפסקה (22–23)
    audio = np.concatenate([tone(22.0), silence(1.0), tone(30.0)])
    first = cut_points(audio, SR)[0]
    assert 22.0 <= first["end"] <= 23.0


def test_short_recording_is_one_clip_and_empty_gives_nothing():
    assert cut_points(tone(12.5), SR) == [{"start": 0.0, "end": 12.5}]
    assert cut_points(np.zeros(0, dtype="float32"), SR) == []


def test_quiet_speech_is_kept_inside_the_clips():
    """הנקודה כולה: קטע שקט מאוד (שגלאי דיבור היה זורק) נשאר בתוך הקטעים."""
    audio = np.concatenate([tone(25.0), tone(25.0, amplitude=0.001), tone(25.0)])
    clips = cut_points(audio, SR)
    covered = sum(min(clip["end"], 50.0) - max(clip["start"], 25.0) for clip in clips
                  if clip["end"] > 25.0 and clip["start"] < 50.0)
    assert covered == pytest.approx(25.0, abs=0.01)


def settings(**values):
    return TranscribeSettings(fast_mode=True, **values)


def test_cut_only_turns_the_detector_off_in_batched_mode_only_when_asked():
    kind, kwargs = build_transcribe_kwargs(settings(vad_cut_only=True), "he", prompt=None, hotwords=None)
    assert kind == "batched" and kwargs["vad_filter"] is False and "vad_parameters" not in kwargs
    kind, kwargs = build_transcribe_kwargs(settings(), "he", prompt=None, hotwords=None)
    assert kind == "batched" and "vad_filter" not in kwargs          # בלי השדה: בדיוק כמו קודם


def test_the_server_sends_clips_that_cover_everything_only_with_the_field():
    calls = []

    class FakePipeline:
        def __init__(self, model):
            pass

        def transcribe(self, audio, **kwargs):
            calls.append((audio, kwargs))
            return iter(()), None

    audio = np.concatenate([tone(40.0), silence(1.0), tone(30.0)])
    with patch("faster_whisper.BatchedInferencePipeline", FakePipeline), \
            patch("faster_whisper.audio.decode_audio", lambda path, sampling_rate=16000: audio):
        server._transcribe_batched(object(), "a.wav", {"vad_filter": False}, SimpleNamespace(vad_cut_only=True))
        server._transcribe_batched(object(), "a.wav", {"batch_size": 8}, SimpleNamespace(vad_cut_only=None))
    sent, kwargs = calls[0]
    clips = kwargs["clip_timestamps"]
    assert sent is audio and clips[0]["start"] == 0.0 and clips[-1]["end"] == pytest.approx(71.0, abs=0.01)
    assert calls[1] == ("a.wav", {"batch_size": 8})                  # בלי השדה: הקובץ עצמו, בלי קטעים


def test_chunk_length_is_sent_only_when_asked_and_only_in_range():
    from transcribe_settings import optional_chunk_length
    assert optional_chunk_length("20") == 20
    for raw in (None, "", "5", "31", "עשרים", "20.5"):
        assert optional_chunk_length(raw) is None
    kind, kwargs = build_transcribe_kwargs(settings(chunk_length=20), "he", prompt=None, hotwords=None)
    assert kind == "batched" and kwargs["chunk_length"] == 20
    _, kwargs = build_transcribe_kwargs(settings(), "he", prompt=None, hotwords=None)
    assert "chunk_length" not in kwargs                               # בלי השדה: בדיוק כמו קודם
    kind, kwargs = build_transcribe_kwargs(TranscribeSettings(fast_mode=False, chunk_length=20), "he",
                                           prompt=None, hotwords=None)
    assert kind == "sequential" and "chunk_length" not in kwargs      # רק במצב מנות


def test_cut_only_respects_the_chunk_length():
    calls = []

    class FakePipeline:
        def __init__(self, model):
            pass

        def transcribe(self, audio, **kwargs):
            calls.append(kwargs)
            return iter(()), None

    audio = tone(100.0)
    with patch("faster_whisper.BatchedInferencePipeline", FakePipeline), \
            patch("faster_whisper.audio.decode_audio", lambda path, sampling_rate=16000: audio):
        server._transcribe_batched(object(), "a.wav", {"vad_filter": False, "chunk_length": 20},
                                   SimpleNamespace(vad_cut_only=True))
    clips = calls[0]["clip_timestamps"]
    assert all(clip["end"] - clip["start"] <= 18.0 + 0.2 for clip in clips)
    assert clips[0]["start"] == 0.0 and clips[-1]["end"] == pytest.approx(100.0, abs=0.01)


@pytest.mark.parametrize("extra_samples", [1, 7, 9, 15, 8001, 15999])
def test_last_clip_never_ends_after_the_recording(extra_samples):
    """המנוע הופך כל זמן לדגימות (int(שניות * 16000)) ובודק שסכום הקטעים לא ארוך מההקלטה.

    כשסוף ההקלטה עוגל למעלה, הבדיקה הזו נכשלה בשיעור אמיתי והתמלול כולו נפל.
    """
    audio = np.zeros(16000 * 95 + extra_samples, dtype="float32")
    clips = cut_points(audio, 16000)
    in_samples = [{k: int(v * 16000) for k, v in clip.items()} for clip in clips]
    assert in_samples[-1]["end"] <= len(audio)
    assert sum(c["end"] - c["start"] for c in in_samples) <= len(audio)
    # ועדיין לא מאבדים יותר מאלפית שנייה בסוף
    assert len(audio) - in_samples[-1]["end"] <= 32
