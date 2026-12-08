# -*- coding: utf-8 -*-
"""בדיקות לנתיב תיקון הטקסט בשרת. אף בדיקה אינה פונה לממשק האמיתי ואינה עולה כסף.

הדבר החשוב ביותר שנבדק כאן: הנתיב מוציא כסף מחשבון המשתמש, והשרת פתוח לרשת.
לכן בקשה שאינה מהמחשב הזה — או שהגיעה דרך מנהרה מהאינטרנט — חייבת להידחות
לפני שנשלח משהו לממשק.
"""
import os
import sys
from types import SimpleNamespace

import pytest
from flask import Flask

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import text_correction as tc  # noqa: E402


class FakeStream:
    """מחקה תשובה בזרימה מהממשק."""

    def __init__(self, text, stop_reason="end_turn"):
        self.text_stream = [text]
        self._final = SimpleNamespace(stop_reason=stop_reason,
                                      usage=SimpleNamespace(input_tokens=100, output_tokens=50))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def get_final_message(self):
        return self._final


class FakeClient:
    """לקוח מדומה: מחזיר את הטקסט שקיבל עם תיקון קבוע, ורושם כל פנייה."""

    def __init__(self, stop_reason="end_turn", reject_first_shapes=0):
        self.calls = []
        self.stop_reason = stop_reason
        self.reject = reject_first_shapes
        self.messages = SimpleNamespace(stream=self._stream)

    def _stream(self, **kwargs):
        self.calls.append(kwargs)
        if self.reject > 0:
            self.reject -= 1
            raise RuntimeError("thinking.type is not supported for this model")
        source = kwargs["messages"][0]["content"]
        return FakeStream(source.replace("אברייסה", "הברייתא"), self.stop_reason)


@pytest.fixture()
def app(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(tc, "api_key", lambda: "sk-ant-test")
    monkeypatch.setattr(tc, "make_client", lambda key: fake)
    monkeypatch.setattr(tc, "THINKING_SHAPES", {})
    application = Flask(__name__)
    tc.register_text_correction_routes(application)
    application.fake = fake
    return application


def post(app, body, **kwargs):
    kwargs.setdefault("environ_base", {"REMOTE_ADDR": "127.0.0.1"})
    return app.test_client().post("/claude-edit", json=body, **kwargs)


GOOD = {"text": "אמר אברייסה דרבי.", "system": "תקן", "model": "claude-opus-5-5", "chunked": True}


# ── מי רשאי לפנות ─────────────────────────────────────────────────────

def test_a_request_from_this_computer_is_served(app):
    response = post(app, GOOD)
    assert response.status_code == 200
    assert response.get_json()["text"] == "אמר הברייתא דרבי."


def test_a_request_from_another_computer_is_refused_before_anything_is_sent(app):
    response = post(app, GOOD, environ_base={"REMOTE_ADDR": "192.168.1.50"})
    assert response.status_code == 403
    assert app.fake.calls == []                      # לא יצאה שום פנייה, ולא הוצא כסף


@pytest.mark.parametrize("header", ["X-Forwarded-For", "Cf-Connecting-Ip", "Cf-Ray"])
def test_a_request_that_came_through_a_tunnel_is_refused(app, header):
    # מנהרה רצה על המחשב, ולכן הכתובת נראית מקומית — הכותרת היא שמסגירה
    response = post(app, GOOD, headers={header: "203.0.113.9"})
    assert response.status_code == 403
    assert app.fake.calls == []


def test_a_request_addressed_to_a_public_tunnel_name_is_refused(app):
    # שרת ההגשה מוחק את X-Forwarded-For לפני שהקוד רואה אותו — כך התגלה מול השרת
    # האמיתי. מה שנשאר הוא השם שאליו פנתה הבקשה: השם הציבורי של המנהרה.
    response = post(app, GOOD, headers={"Host": "some-words.trycloudflare.com"})
    assert response.status_code == 403
    assert app.fake.calls == []


@pytest.mark.parametrize("origin", [
    "https://attacker-page.trycloudflare.com",     # כל אחד יכול לפתוח מנהרה כזאת בחינם
    "https://someone-elses-app.lovable.app",
    "https://evil.example",
    "null",                                        # דף מקובץ מקומי או ממסגרת חסומה
])
def test_a_foreign_web_page_in_the_users_browser_cannot_spend_their_money(app, origin):
    response = post(app, GOOD, headers={"Origin": origin})
    assert response.status_code == 403
    assert app.fake.calls == []


@pytest.mark.parametrize("origin", ["http://localhost:8080", "http://127.0.0.1:8080", "http://localhost:8081"])
def test_the_site_opened_on_this_computer_is_served(app, origin):
    assert post(app, GOOD, headers={"Origin": origin}).status_code == 200


def test_an_origin_the_user_explicitly_approved_is_served(app, monkeypatch):
    monkeypatch.setenv("CLAUDE_EDIT_ALLOWED_ORIGINS", "https://my-own-site.lovable.app")
    assert post(app, GOOD, headers={"Origin": "https://my-own-site.lovable.app"}).status_code == 200
    assert post(app, GOOD, headers={"Origin": "https://other.lovable.app"}).status_code == 403


def test_a_non_json_request_that_skips_the_browsers_permission_check_costs_nothing(app):
    # בקשה "פשוטה" אינה עוברת בדיקת הרשאה מוקדמת בדפדפן. היא חייבת להיכשל בעצמה.
    response = app.test_client().post("/claude-edit", data='{"text":"x","system":"y","model":"claude-opus-5-5"}',
                                      content_type="text/plain", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert response.status_code == 400
    assert app.fake.calls == []


def test_a_remote_request_is_allowed_only_when_the_server_key_already_guarded_it(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(tc, "api_key", lambda: "sk-ant-test")
    monkeypatch.setattr(tc, "make_client", lambda key: fake)
    application = Flask(__name__)
    tc.register_text_correction_routes(application, key_is_enforced=lambda: True)
    response = application.test_client().post("/claude-edit", json=GOOD,
                                              environ_base={"REMOTE_ADDR": "192.168.1.50"})
    assert response.status_code == 200


# ── בקשות לא תקינות ───────────────────────────────────────────────────

@pytest.mark.parametrize("change,status", [
    ({"text": ""}, 400),
    ({"system": ""}, 400),
    ({"model": "gemini-2.5-flash"}, 400),            # מודל שאינו של קלוד אינו מוחלף בשקט
    ({"text": "א" * (tc.MAX_TEXT_CHARS + 1)}, 413),
])
def test_bad_requests_are_refused_and_cost_nothing(app, change, status):
    response = post(app, {**GOOD, **change})
    assert response.status_code == status
    assert app.fake.calls == []


def test_missing_key_gives_a_clear_message(app, monkeypatch):
    def no_key():
        raise tc.MissingKey("אין מפתח גישה לקלוד במחשב")
    monkeypatch.setattr(tc, "api_key", no_key)
    response = post(app, GOOD)
    assert response.status_code == 503
    assert response.get_json()["missing_key"] is True


def test_the_model_name_from_the_site_is_accepted_with_its_prefix(app):
    response = post(app, {**GOOD, "model": "anthropic/claude-opus-5-5"})
    assert response.status_code == 200
    assert response.get_json()["model"] == "claude-opus-5-5"
    assert app.fake.calls[0]["model"] == "claude-opus-5-5"


# ── מה שנמדד נשמר ─────────────────────────────────────────────────────

def test_a_long_transcript_is_cut_into_chunks_and_put_back_in_order(app):
    text = " ".join(f"משפט מספר {number} על אברייסה." for number in range(400))
    response = post(app, {**GOOD, "text": text})
    body = response.get_json()
    assert body["chunks"] > 1
    assert body["text"] == text.replace("אברייסה", "הברייתא")
    assert body["tokens"] == {"in": 100 * body["chunks"], "out": 50 * body["chunks"], "cache_read": 0, "cache_write": 0}
    assert body["dollars"] > 0


def test_a_cut_off_answer_keeps_the_original_chunk_and_is_reported(monkeypatch):
    fake = FakeClient(stop_reason="max_tokens")
    monkeypatch.setattr(tc, "api_key", lambda: "sk-ant-test")
    monkeypatch.setattr(tc, "make_client", lambda key: fake)
    application = Flask(__name__)
    tc.register_text_correction_routes(application)
    body = post(application, GOOD).get_json()
    assert body["text"] == GOOD["text"]              # המקור, לא תשובה חסרה
    assert body["truncated"] == 1


def test_a_cut_off_answer_to_a_whole_request_is_an_error_not_a_partial_text(monkeypatch):
    fake = FakeClient(stop_reason="max_tokens")
    monkeypatch.setattr(tc, "api_key", lambda: "sk-ant-test")
    monkeypatch.setattr(tc, "make_client", lambda key: fake)
    application = Flask(__name__)
    tc.register_text_correction_routes(application)
    response = post(application, {**GOOD, "chunked": False})
    assert response.status_code == 502


def test_thinking_is_asked_off_and_the_working_shape_is_remembered(monkeypatch):
    fake = FakeClient(reject_first_shapes=1)         # הצורה הראשונה נדחית, השנייה מתקבלת
    monkeypatch.setattr(tc, "THINKING_SHAPES", {})
    text, went_in, came_out, cut = tc.correct_chunk(fake, "claude-opus-5-5", "תקן", "אברייסה", 100)
    assert text == "הברייתא" and not cut
    assert fake.calls[0]["thinking"] == {"type": "between_tools"}
    assert fake.calls[1]["thinking"] == {"type": "adaptive"}
    assert fake.calls[1]["output_config"] == {"effort": "low"}
    assert tc.THINKING_SHAPES["claude-opus-5-5"] == 1
    tc.correct_chunk(fake, "claude-opus-5-5", "תקן", "אברייסה", 100)
    assert len(fake.calls) == 3                      # בפעם הבאה — ישר לצורה שעבדה


def test_an_error_from_the_service_is_reported_without_crashing(monkeypatch):
    class Broken(FakeClient):
        def _stream(self, **kwargs):
            raise RuntimeError("credit balance is too low")
    monkeypatch.setattr(tc, "api_key", lambda: "sk-ant-test")
    monkeypatch.setattr(tc, "make_client", lambda key: Broken())
    application = Flask(__name__)
    tc.register_text_correction_routes(application)
    response = post(application, GOOD)
    assert response.status_code == 502
    assert "credit balance" in response.get_json()["error"]


# ── עיבוד לא דחוף, בחצי מחיר ──────────────────────────────────────────
from types import SimpleNamespace  # noqa: E402

from text_correction import BATCH_DISCOUNT, PRICES, correct_in_batch, usage_dollars  # noqa: E402

NO_CACHE_TOKENS = {"in": 1, "out": 1, "cache_read": 0, "cache_write": 0}


def _usage(went_in=1000, came_out=1000, written=0, read=0):
    return SimpleNamespace(input_tokens=went_in, output_tokens=came_out,
                           cache_creation_input_tokens=written, cache_read_input_tokens=read)


def _reply(key, text, stop="end_turn", kind="succeeded"):
    message = SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop, usage=_usage())
    return SimpleNamespace(custom_id=key, result=SimpleNamespace(type=kind, message=message))


class _Batches:
    def __init__(self, replies, rounds=2):
        self.replies, self.rounds, self.sent = replies, rounds, None

    def create(self, requests):
        self.sent = requests
        return SimpleNamespace(id="b1")

    def retrieve(self, batch_id):
        self.rounds -= 1
        status = "ended" if self.rounds <= 0 else "in_progress"
        return SimpleNamespace(id=batch_id, processing_status=status, request_counts=SimpleNamespace(processing=1))

    def results(self, batch_id):
        return self.replies


def _client(replies, rounds=2):
    batches = _Batches(replies, rounds)
    return SimpleNamespace(messages=SimpleNamespace(batches=batches)), batches


def test_the_batch_price_is_half_and_counts_the_cached_instruction():
    model = "claude-fable-5-2"
    price_in, price_out = PRICES[model]
    full = usage_dollars(model, _usage(1_000_000, 1_000_000))
    assert abs(full - (price_in + price_out)) < 1e-9
    assert abs(usage_dollars(model, _usage(1_000_000, 1_000_000), BATCH_DISCOUNT) - full / 2) < 1e-9
    cached = usage_dollars(model, _usage(0, 0, written=1_000_000, read=1_000_000))
    assert abs(cached - price_in * 1.275) < 1e-9                   # כתיבה 125% וקריאה 2.5% (פייבל 5.2)


@pytest.mark.parametrize("model, read_dollars", [
    ("claude-opus-5-5", 0.20),     # 5% מ-4 דולר
    ("claude-sonnet-5-5", 0.10),   # 5% מ-2 דולר
    ("claude-fable-5-2", 0.20),    # 2.5% מ-8 דולר
    ("claude-haiku-5-5", 0.01),    # 10% מ-0.10 דולר
])
def test_reading_the_cached_instruction_costs_what_the_price_list_says(model, read_dollars):
    """מחיר קריאה של מיליון יחידות מהזיכרון, לפי מחירון הממשק (08.12.2026).
    עד היום חושב 10% לכל המודלים, וזה הכפיל את מחיר הקריאה של אופוס 5.5 ושל סונט 5.5."""
    assert abs(usage_dollars(model, _usage(0, 0, read=1_000_000)) - read_dollars) < 1e-9
    assert abs(usage_dollars(model, _usage(0, 0, written=1_000_000)) - PRICES[model][0] * 1.25) < 1e-9


def test_every_chunk_is_sent_with_the_same_instruction_and_comes_back_by_its_name():
    client, batches = _client([_reply("b--1", "תיקון שני"), _reply("a--0", "תיקון ראשון")])
    naps = []
    out = correct_in_batch(client, "claude-fable-5-2", [("a--0", "הנחיה", "קטע א"), ("b--1", "הנחיה", "קטע ב")],
                           sleep=naps.append)
    assert out["a--0"]["text"] == "תיקון ראשון" and out["b--1"]["text"] == "תיקון שני"
    assert len(batches.sent) == 2 and len(naps) == 1                # המתין סיבוב אחד עד שהעיבוד הסתיים
    params = batches.sent[0]["params"]
    # בעיבוד הלא דחוף ההנחיה נשמרת בזיכרון לשעה: הקטעים מעובדים לאורך עד שעה (08.12.2026)
    assert params["system"][0]["text"] == "הנחיה"
    assert params["system"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert params["messages"] == [{"role": "user", "content": "קטע א"}]
    assert out["a--0"]["dollars"] > 0


def test_a_chunk_that_failed_was_cut_or_never_came_back_stays_as_it_was():
    replies = [_reply("cut", "חצי תשו", stop="max_tokens"), _reply("bad", "", kind="errored")]
    client, _ = _client(replies, rounds=1)
    jobs = [("cut", "ה", "המקור של הקטוע"), ("bad", "ה", "המקור של הכושל"), ("lost", "ה", "המקור של האבוד")]
    out = correct_in_batch(client, "claude-fable-5-2", jobs, sleep=lambda seconds: None)
    assert out["cut"]["text"] == "המקור של הקטוע" and out["cut"]["truncated"]
    assert out["bad"]["text"] == "המקור של הכושל" and out["bad"]["failed"] == "errored"
    assert out["lost"]["text"] == "המקור של האבוד" and out["lost"]["failed"] == "missing"


# ── תמלול שני כעד נוסף ("דיוק מרבי") ───────────────────────────────────

class WitnessClient(FakeClient):
    """מתקן מדומה שמבין את שני הקטעים: מתקן רק את הראשי, ולוקח שם מהתמלול השני כשהם חלוקים."""

    def _stream(self, **kwargs):
        self.calls.append(kwargs)
        message = kwargs["messages"][0]["content"]
        main = message.split("<main_transcript>")[1].split("</main_transcript>")[0].strip()
        second = message.split("<second_transcript>")[1].split("</second_transcript>")[0]
        if "אליעזר" in second:
            main = main.replace("אלעזר", "אליעזר")
        return FakeStream(main, self.stop_reason)


def _witness_app(monkeypatch, fake):
    monkeypatch.setattr(tc, "api_key", lambda: "sk-ant-test")
    monkeypatch.setattr(tc, "make_client", lambda key: fake)
    monkeypatch.setattr(tc, "THINKING_SHAPES", {})
    application = Flask(__name__)
    tc.register_text_correction_routes(application)
    return application


TWO = {"text": "אמר רבי אלעזר הלכה.", "second_text": "אמר רבי אליעזר הלכה", "system": "תקן",
       "model": "claude-opus-5-5", "chunked": True}


def test_the_second_transcript_reaches_the_corrector_and_only_the_main_one_comes_back(monkeypatch):
    fake = WitnessClient()
    body = post(_witness_app(monkeypatch, fake), TWO).get_json()
    assert body["text"] == "אמר רבי אליעזר הלכה."
    sent = fake.calls[0]["messages"][0]["content"]
    assert sent.index("אלעזר") < sent.index("אליעזר")          # הראשי קודם, והעד אחריו
    assert "<" not in body["text"]                               # בלי סימוני קטעים בתוצאה


def test_each_chunk_gets_its_own_part_of_the_second_transcript(monkeypatch):
    fake = WitnessClient()
    main = " ".join(f"משפט מספר {number} של רבי אלעזר." for number in range(400))
    second = main.replace(".", "").replace("אלעזר", "אליעזר")
    body = post(_witness_app(monkeypatch, fake), {**TWO, "text": main, "second_text": second}).get_json()
    assert body["chunks"] > 1
    assert body["text"] == main.replace("אלעזר", "אליעזר")
    seen = " ".join(call["messages"][0]["content"].split("<second_transcript>")[1].split("</second_transcript>")[0]
                    for call in sorted(fake.calls, key=lambda call: int(call["messages"][0]["content"].split("מספר ")[1].split()[0])))
    assert seen.split() == second.split()                        # כל מילה של העד נשלחה פעם אחת בדיוק


def test_an_answer_that_repeats_the_second_transcript_is_dropped_and_the_main_text_kept(monkeypatch):
    # המתקן המדומה הרגיל מחזיר את כל ההודעה, כולל התמלול השני: אסור שזה ייכנס לתוצאה
    body = post(_witness_app(monkeypatch, FakeClient()), TWO).get_json()
    assert body["text"] == TWO["text"]


def test_a_cut_off_answer_with_a_second_transcript_returns_the_main_chunk_alone(monkeypatch):
    body = post(_witness_app(monkeypatch, WitnessClient(stop_reason="max_tokens")), TWO).get_json()
    assert body["text"] == TWO["text"]                           # לא ההודעה עם שני התמלולים
    assert body["truncated"] == 1


def test_a_second_transcript_gets_the_longer_answer_limit_that_was_measured(monkeypatch):
    fake = WitnessClient()
    post(_witness_app(monkeypatch, fake), TWO)
    assert fake.calls[0]["max_tokens"] == tc.WITNESS_MAX_TOKENS == 16000
    plain = FakeClient()
    post(_witness_app(monkeypatch, plain), GOOD)
    assert plain.calls[0]["max_tokens"] == tc.CHUNK_MAX_TOKENS  # בלי עד שני דבר לא השתנה


def test_a_second_transcript_without_chunks_is_refused_and_costs_nothing(monkeypatch):
    fake = WitnessClient()
    response = post(_witness_app(monkeypatch, fake), {**TWO, "chunked": False})
    assert response.status_code == 400 and fake.calls == []


def test_a_huge_second_transcript_is_refused_and_costs_nothing(monkeypatch):
    fake = WitnessClient()
    response = post(_witness_app(monkeypatch, fake), {**TWO, "second_text": "מילה " * 100_000})
    assert response.status_code == 413 and fake.calls == []


# ── חצי מחיר: עיבוד לא דחוף ברקע (03.12.2026) ──────────────────────────────────

def test_batch_correction_keeps_witness_rules_and_sums_the_cost():
    def fake_batch(client, model, jobs, max_tokens):
        out = {}
        for key, _system, message in jobs:
            out[key] = {"text": "<second_transcript>x</second_transcript>" if key == "part-0" else "תוקן",
                        "tokens_in": 10, "tokens_out": 5, "truncated": False, "dollars": 0.5}
        return out
    text = " ".join(["מילה"] * 1500) + "."
    tc.THINKING_SHAPES["claude-opus-5-5"] = 0       # הצורה כבר ידועה: הכול בעיבוד הלא דחוף
    result = tc.correct_text_batch(None, "claude-opus-5-5", "תקן", text, second_text=text, batch=fake_batch)
    assert result["chunks"] >= 2
    assert result["text"].startswith("מילה")        # תשובה שהחזירה את העד נפסלה, והקטע המקורי נשמר
    assert result["dollars"] == 0.5 * result["chunks"]


def test_batch_request_returns_a_job_and_the_result_is_kept(app, monkeypatch, tmp_path):
    import time as _time
    monkeypatch.setattr(tc, "JOBS_DIR", str(tmp_path))
    monkeypatch.setattr(tc, "correct_text_batch", lambda *a, **k: {
        "text": "טקסט מתוקן", "tokens_in": 1, "tokens_out": 1, "chunks": 1, "truncated": 0, "dollars": 0.01})
    response = post(app, {**GOOD, "batch": True})
    assert response.status_code == 202
    job = response.get_json()["job"]
    for _ in range(50):
        state = app.test_client().get(f"/claude-edit/job/{job}", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
        if state["status"] != "running":
            break
        _time.sleep(0.05)
    assert state == {"status": "done", "text": "טקסט מתוקן", "model": "claude-opus-5-5", "chunks": 1,
                     "truncated": 0, "dollars": 0.01, "tokens": NO_CACHE_TOKENS}


def test_a_job_that_finishes_while_its_state_is_read_keeps_its_result(app, monkeypatch, tmp_path):
    """מרוץ שנתפס בגיטהאב (07.12.2026): השאילתה קראה "רצה" מהקובץ, העבודה הסתיימה
    והוצאה מרשימת הפעילות, והשאילתה חשבה שהשרת הופעל מחדש — ודרסה את התוצאה ב"נכשלה".
    כאן העבודה מסתיימת בדיוק בין קריאת הקובץ לבדיקת הרשימה, בכל הרצה."""
    import json as _json
    import threading
    import time as _time
    monkeypatch.setattr(tc, "JOBS_DIR", str(tmp_path))
    release = threading.Event()

    def batch_that_waits(*a, **k):
        release.wait(5)
        return {"text": "טקסט מתוקן", "tokens_in": 1, "tokens_out": 1, "chunks": 1, "truncated": 0, "dollars": 0.01}

    monkeypatch.setattr(tc, "correct_text_batch", batch_that_waits)
    job = post(app, {**GOOD, "batch": True}).get_json()["job"]
    path = tmp_path / f"{job}.json"
    real_load = _json.load

    def load_then_let_the_job_finish(handle):
        state = real_load(handle)
        if state.get("status") == "running" and not release.is_set():
            release.set()                                # העבודה מסתיימת עכשיו, אחרי שהמצב הישן כבר נקרא
            for _ in range(100):
                if '"done"' in path.read_text(encoding="utf-8"):
                    break
                _time.sleep(0.02)
            _time.sleep(0.1)                             # גם ההוצאה מרשימת הפעילות כבר קרתה
        return state

    monkeypatch.setattr(tc.json, "load", load_then_let_the_job_finish)
    client = app.test_client()
    first = client.get(f"/claude-edit/job/{job}", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
    assert first["status"] in ("running", "done")
    second = client.get(f"/claude-edit/job/{job}", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
    assert second == {"status": "done", "text": "טקסט מתוקן", "model": "claude-opus-5-5", "chunks": 1,
                      "truncated": 0, "dollars": 0.01, "tokens": NO_CACHE_TOKENS}


def test_job_lookup_is_local_only_and_validates_the_id(app):
    client = app.test_client()
    assert client.get("/claude-edit/job/abc", environ_base={"REMOTE_ADDR": "127.0.0.1"}).status_code == 400
    assert client.get("/claude-edit/job/" + "a" * 32, environ_base={"REMOTE_ADDR": "10.0.0.5"}).status_code == 403


def test_batch_learns_the_thinking_shape_with_one_live_chunk_first(monkeypatch):
    monkeypatch.setattr(tc, "THINKING_SHAPES", {})
    live, batched = [], []
    monkeypatch.setattr(tc, "correct_chunk", lambda c, m, s, message, mt, **_: (live.append(message) or ("חי", 1, 1, False)))
    def fake_batch(client, model, jobs, max_tokens):
        batched.extend(key for key, _, _ in jobs)
        return {key: {"text": "באצווה", "tokens_in": 1, "tokens_out": 1, "truncated": False, "dollars": 0.1} for key, _, _ in jobs}
    text = " ".join(["מילה"] * 1500) + "."
    result = tc.correct_text_batch(None, "claude-opus-5-5", "תקן", text, batch=fake_batch)
    assert len(live) == 1 and "part-0" not in batched and batched
    assert result["text"].startswith("חי")


def test_batch_where_every_part_failed_is_an_error_not_the_original(monkeypatch):
    monkeypatch.setattr(tc, "THINKING_SHAPES", {"claude-opus-5-5": 0})
    failing = lambda client, model, jobs, mt: {key: {"text": c, "truncated": True, "failed": "errored"} for key, _, c in jobs}  # noqa: E731
    with pytest.raises(RuntimeError):
        tc.correct_text_batch(None, "claude-opus-5-5", "תקן", "אמר רבי.", batch=failing)


def test_a_job_left_running_by_a_restarted_server_is_reported_as_cut(app, monkeypatch, tmp_path):
    import json as _json
    monkeypatch.setattr(tc, "JOBS_DIR", str(tmp_path))
    job = "c" * 32
    (tmp_path / f"{job}.json").write_text(_json.dumps({"status": "running", "model": "m"}), encoding="utf-8")
    state = app.test_client().get(f"/claude-edit/job/{job}", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
    assert state["status"] == "failed" and "הופעל מחדש" in state["error"]


class APIConnectionError(Exception):
    """באותו שם כמו התקלה של ספריית קלוד — הזיהוי הוא לפי שם הסוג."""


def test_a_moment_without_connection_while_waiting_does_not_lose_the_batch():
    client, batches = _client([_reply("a", "תוקן")], rounds=2)
    real, fails = batches.retrieve, [2]
    def flaky(batch_id):
        if fails[0]:
            fails[0] -= 1
            raise APIConnectionError("Connection error.")
        return real(batch_id)
    batches.retrieve = flaky
    out = correct_in_batch(client, "claude-fable-5-2", [("a", "הנחיה", "קטע")], sleep=lambda s: None)
    assert out["a"]["text"] == "תוקן"


def test_a_real_error_while_waiting_is_not_retried():
    client, batches = _client([_reply("a", "תוקן")])
    def broken(batch_id):
        raise ValueError("מפתח שגוי")
    batches.retrieve = broken
    with pytest.raises(ValueError):
        correct_in_batch(client, "claude-fable-5-2", [("a", "הנחיה", "קטע")], sleep=lambda s: None)


def test_a_chunk_whose_connection_dropped_is_sent_again(monkeypatch):
    calls, naps = [], []
    def once(client, model, system, chunk, max_tokens, **_):
        calls.append(chunk)
        if len(calls) == 1:
            raise APIConnectionError("Connection error.")
        return "תוקן", 1, 1, False
    monkeypatch.setattr(tc, "_correct_chunk_once", once)
    assert tc.correct_chunk(None, "claude-fable-5-2", "הנחיה", "קטע", 100, sleep=naps.append) == ("תוקן", 1, 1, False)
    assert len(calls) == 2 and len(naps) == 1


def test_a_chunk_with_a_real_error_is_not_sent_again(monkeypatch):
    calls = []
    def once(client, model, system, chunk, max_tokens, **_):
        calls.append(chunk)
        raise ValueError("בקשה פגומה")
    monkeypatch.setattr(tc, "_correct_chunk_once", once)
    with pytest.raises(ValueError):
        tc.correct_chunk(None, "claude-fable-5-2", "הנחיה", "קטע", 100, sleep=lambda s: None)
    assert len(calls) == 1


class CutOnceClient(FakeClient):
    """נקטע בפעם הראשונה בלבד — כמו קטע אמיתי שנקטע בתקרה של 8,000 ועבר בתקרה כפולה."""

    def _stream(self, **kwargs):
        self.stop_reason = "max_tokens" if not self.calls else "end_turn"
        return super()._stream(**kwargs)


def test_a_cut_chunk_is_sent_again_once_with_a_double_limit_and_gets_corrected():
    fake = CutOnceClient()
    result = tc.correct_text(fake, "claude-fable-5-2", "הנחיה", "אמר אברייסה כך", workers=1)
    assert result["text"] == "אמר הברייתא כך" and result["truncated"] == 0
    assert len(fake.calls) == 2 and fake.calls[1]["max_tokens"] >= tc.RETRY_CUT_MAX_TOKENS


# ── המשך עבודה לא דחופה אחרי הפעלה מחדש של השרת (מפת הכשלים 06.12.2026, ממצא 15) ──

def test_batch_id_is_saved_and_a_restarted_server_resumes_the_paid_job(app, monkeypatch, tmp_path):
    import json as _json
    import time as _time
    monkeypatch.setattr(tc, "JOBS_DIR", str(tmp_path))
    seen = {}

    def first_run(*args, on_batch_created=None, resume_batch_id=None, **kwargs):
        on_batch_created("batch-123")                 # העבודה נשלחה לקלוד
        import threading as _threading
        _threading.Event().wait(3)                    # והשרת "נפל" לפני שהתשובה חזרה: התשובה לא מגיעה

    monkeypatch.setattr(tc, "correct_text_batch", first_run)
    response = post(app, {**GOOD, "batch": True})
    job = response.get_json()["job"]
    _time.sleep(0.2)
    saved = _json.loads((tmp_path / f"{job}.json").read_text(encoding="utf-8"))
    assert saved["status"] == "running" and saved["batch_id"] == "batch-123" and saved["text"]

    def resumed(*args, on_batch_created=None, resume_batch_id=None, **kwargs):
        seen["resume"] = resume_batch_id
        return {"text": "התוצאה ששולמה", "tokens_in": 1, "tokens_out": 1, "chunks": 1, "truncated": 0, "dollars": 0.01}

    monkeypatch.setattr(tc, "correct_text_batch", resumed)
    # שרת חדש: אין לו את העבודה ברשימת העבודות הפעילות
    fresh = Flask("שרת-חדש")
    tc.register_text_correction_routes(fresh)
    state = fresh.test_client().get(f"/claude-edit/job/{job}", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
    assert state["status"] == "running" and state.get("resumed") and "text" not in state
    for _ in range(50):
        state = fresh.test_client().get(f"/claude-edit/job/{job}", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
        if state["status"] != "running":
            break
        _time.sleep(0.05)
    assert seen["resume"] == "batch-123"
    assert state["status"] == "done" and state["text"] == "התוצאה ששולמה"


def test_resume_reads_the_existing_batch_instead_of_paying_again():
    created, retrieved = [], []

    class Batches:
        def create(self, requests):
            created.append(1)
            return type("B", (), {"id": "new", "processing_status": "ended"})()

        def retrieve(self, batch_id):
            retrieved.append(batch_id)
            return type("B", (), {"id": batch_id, "processing_status": "ended"})()

        def results(self, batch_id):
            return []

    client = type("C", (), {"messages": type("M", (), {"batches": Batches()})()})()
    tc.THINKING_SHAPES.setdefault("claude-opus-5-5", 0)
    out = tc.correct_in_batch(client, "claude-opus-5-5", [("part-0", "הנחיה", "קטע")], resume_id="old",
                              sleep=lambda _s: None)
    assert created == [] and set(retrieved) == {"old"}       # לא נשלחה עבודה חדשה, ולא שולם שוב
    assert out["part-0"]["failed"] == "missing"
    ids = []
    tc.correct_in_batch(client, "claude-opus-5-5", [("part-0", "הנחיה", "קטע")], on_created=ids.append,
                        sleep=lambda _s: None)
    assert created == [1] and ids == ["new"]


# ── חיסכון בעלות: זיכרון להנחיה, ספירה לפני שליחה ותקרה (08.12.2026) ──────────

class CacheStream(FakeStream):
    """תשובה מדומה שמדווחת גם על קריאה וכתיבה לזיכרון, כמו הממשק האמיתי."""

    def __init__(self, text, written, read):
        super().__init__(text)
        self._final.usage = SimpleNamespace(input_tokens=100, output_tokens=50,
                                            cache_creation_input_tokens=written, cache_read_input_tokens=read)


class CountingClient(FakeClient):
    """לקוח מדומה שיודע גם לספור יחידות (בלי רשת). הקטע הראשון כותב לזיכרון, השאר קוראים."""

    def __init__(self, tokens_per_char=1, system_tokens=2000):
        super().__init__()
        self.counted = []
        self.per_char, self.system_tokens = tokens_per_char, system_tokens
        self.messages = SimpleNamespace(stream=self._stream, count_tokens=self._count)

    def _count(self, model, system, messages):
        self.counted.append(messages)
        body = messages[0]["content"]
        return SimpleNamespace(input_tokens=self.system_tokens + len(body) * self.per_char)

    def _stream(self, **kwargs):
        self.calls.append(kwargs)
        source = kwargs["messages"][0]["content"]
        first = len(self.calls) == 1
        return CacheStream(source.replace("אברייסה", "הברייתא"), 2000 if first else 0, 0 if first else 2000)


def _app_with(monkeypatch, fake):
    monkeypatch.setattr(tc, "api_key", lambda: "sk-ant-test")
    monkeypatch.setattr(tc, "make_client", lambda key: fake)
    monkeypatch.setattr(tc, "THINKING_SHAPES", {})
    application = Flask(__name__)
    tc.register_text_correction_routes(application)
    return application


LONG = " ".join(f"משפט מספר {number} על אברייסה." for number in range(400))


def test_the_instruction_is_marked_for_the_cache_on_every_chunk(app):
    post(app, {**GOOD, "text": LONG})
    assert len(app.fake.calls) > 1
    for call in app.fake.calls:
        assert call["system"] == [{"type": "text", "text": "תקן", "cache_control": {"type": "ephemeral"}}]


def test_the_meter_does_not_change_the_corrected_text():
    plain = tc.correct_text(FakeClient(), "claude-opus-5-5", "תקן", LONG)
    meter = tc.UsageMeter()
    measured = tc.correct_text(FakeClient(), "claude-opus-5-5", "תקן", LONG, meter=meter)
    assert measured["text"] == plain["text"] == LONG.replace("אברייסה", "הברייתא")
    assert meter.tokens_in == 100 * measured["chunks"] and meter.tokens_out == 50 * measured["chunks"]


def test_the_answer_reports_cache_tokens_and_dollars_that_include_them(monkeypatch):
    fake = CountingClient()
    body = post(_app_with(monkeypatch, fake), {**GOOD, "text": LONG}).get_json()
    chunks = body["chunks"]
    assert body["text"] == LONG.replace("אברייסה", "הברייתא")
    assert body["tokens"] == {"in": 100 * chunks, "out": 50 * chunks,
                              "cache_write": 2000, "cache_read": 2000 * (chunks - 1)}
    price_in, price_out = PRICES["claude-opus-5-5"]
    expected = (100 * chunks * price_in + 50 * chunks * price_out + 2000 * 1.25 * price_in
                + 2000 * (chunks - 1) * 0.05 * price_in) / 1_000_000
    assert abs(body["dollars"] - round(expected, 4)) < 1e-4
    assert body["estimate"]["counted"] is True and body["estimate"]["system_tokens"] == 2001  # ההנחיה ועוד נקודה אחת
    assert len(fake.counted) == 2                     # שתי ספירות בלבד לכל השיעור


def test_a_request_over_the_cap_is_refused_before_anything_is_sent(monkeypatch):
    monkeypatch.setenv("CLAUDE_EDIT_MAX_DOLLARS", "0.5")
    fake = CountingClient(tokens_per_char=200)        # שיעור "ענק": הרבה יחידות לכל אות
    response = post(_app_with(monkeypatch, fake), {**GOOD, "text": LONG})
    assert response.status_code == 402
    body = response.get_json()
    assert body["over_cap"] and body["estimate"]["dollars"] > body["estimate"]["cap_dollars"] == 0.5
    assert "התקרה" in body["error"]
    assert fake.calls == []                           # לא נשלח שום תיקון


def test_a_batch_request_over_the_cap_starts_no_job(monkeypatch, tmp_path):
    monkeypatch.setattr(tc, "JOBS_DIR", str(tmp_path))
    fake = CountingClient(tokens_per_char=200)
    response = post(_app_with(monkeypatch, fake), {**GOOD, "text": LONG, "batch": True, "max_dollars": 0.01})
    assert response.status_code == 402
    assert list(tmp_path.iterdir()) == [] and fake.calls == []


def test_the_site_can_lower_the_cap_but_not_raise_it(monkeypatch):
    monkeypatch.setenv("CLAUDE_EDIT_MAX_DOLLARS", "2")
    assert tc.max_dollars() == 2.0
    assert tc.max_dollars(0.5) == 0.5
    assert tc.max_dollars(100) == 2.0
    assert tc.max_dollars("לא מספר") == 2.0
    monkeypatch.delenv("CLAUDE_EDIT_MAX_DOLLARS")
    assert tc.max_dollars() == tc.DEFAULT_MAX_DOLLARS


def test_the_estimate_counts_the_instruction_once_and_reads_it_from_the_cache_after():
    fake = CountingClient(system_tokens=1000)
    estimate = tc.estimate_cost(fake, "claude-opus-5-5", "תקן", ["א" * 100, "ב" * 100, "ג" * 100])
    assert estimate["system_tokens"] == 1001 and estimate["requests"] == 3
    assert estimate["dollars"] < estimate["without_cache_dollars"]
    short = tc.estimate_cost(CountingClient(system_tokens=100), "claude-opus-5-5", "תקן", ["א" * 100] * 3)
    assert short["dollars"] == short["without_cache_dollars"]   # הנחיה קצרה מדי לא נשמרת בזיכרון


def test_without_a_counter_the_estimate_falls_back_to_text_length():
    estimate = tc.estimate_cost(FakeClient(), "claude-opus-5-5", "תקן", ["א" * 1000])
    assert estimate["counted"] is False and estimate["tokens_in"] >= 500


def test_an_hour_long_cache_write_costs_double_and_batch_reports_cache_fields():
    hour = SimpleNamespace(input_tokens=0, output_tokens=0, cache_creation_input_tokens=1_000_000,
                           cache_read_input_tokens=0,
                           cache_creation=SimpleNamespace(ephemeral_5m_input_tokens=0,
                                                          ephemeral_1h_input_tokens=1_000_000))
    assert abs(usage_dollars("claude-opus-5-5", hour) - 8.0) < 1e-9          # 200% מ-4 דולר
    no_detail = _usage(0, 0, written=1_000_000)
    assert abs(usage_dollars("claude-opus-5-5", no_detail, ttl="1h") - 8.0) < 1e-9
    message = SimpleNamespace(content=[SimpleNamespace(type="text", text="תוקן")], stop_reason="end_turn",
                              usage=_usage(10, 10, written=500, read=300))
    client, _ = _client([SimpleNamespace(custom_id="a", result=SimpleNamespace(type="succeeded", message=message))], 1)
    out = correct_in_batch(client, "claude-opus-5-5", [("a", "הנחיה", "קטע")], sleep=lambda s: None)
    assert out["a"]["cache_write"] == 500 and out["a"]["cache_read"] == 300
