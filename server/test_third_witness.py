# -*- coding: utf-8 -*-
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from second_witness import clean_answer, with_witness, with_witnesses  # noqa: E402
from text_correction import witness_messages  # noqa: E402


def test_without_a_third_witness_nothing_changes():
    assert with_witnesses("א ב", "א ג") == with_witness("א ב", "א ג")
    assert with_witnesses("א ב", "") == "א ב"


def test_the_third_witness_follows_the_second():
    message = with_witnesses("א ב", "א ג", "א ד")
    assert message.index("<second_transcript>") < message.index("<third_transcript>")
    assert "א ד" in message


def test_a_lone_third_witness_takes_the_second_place():
    assert with_witnesses("א ב", "", "א ד") == with_witness("א ב", "א ד")


def test_an_answer_that_returns_a_witness_is_rejected():
    assert clean_answer("<third_transcript>x</third_transcript>", "מקור") == "מקור"


def test_every_chunk_gets_its_part_of_both_witnesses():
    messages = witness_messages(["אמר רבי אלעזר", "בגמרא שלנו"], "אמר רבי אליעזר בגמרא שלנו", "אמר ר אליעזר בגמרא שלו")
    assert all("<second_transcript>" in m and "<third_transcript>" in m for m in messages)
    assert "שלו" in messages[1] and "שלו" not in messages[0]


def test_without_a_third_the_messages_are_the_measured_ones():
    chunks, second = ["א ב", "ג ד"], "א ב ג ד"
    assert witness_messages(chunks, second, "") == witness_messages(chunks, second)
