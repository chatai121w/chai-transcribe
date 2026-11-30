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
    assert body["tokens"] == {"in": 100 * body["chunks"], "out": 50 * body["chunks"]}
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
