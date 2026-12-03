"""בדיקות לעוזר החי באתר: היומן, עצירה והמשך, והגנה מבקשות שלא מהמחשב הזה."""
import pytest
from flask import Flask

import live_assistant as la


@pytest.fixture()
def client(tmp_path):
    app = Flask(__name__)
    la.register_assistant_routes(app, allowed=lambda req: req.remote_addr == "127.0.0.1", store=str(tmp_path))
    return app.test_client(), tmp_path


LOCAL = {"REMOTE_ADDR": "127.0.0.1"}


def test_message_and_reply_are_numbered_in_order(client):
    c, _ = client
    assert c.post("/assistant/message", json={"text": "תדגים תמלול"}, environ_base=LOCAL).get_json()["n"] == 1
    assert c.post("/assistant/reply", json={"text": "מתחיל"}, environ_base=LOCAL).get_json()["n"] == 2
    assert c.post("/assistant/reply", json={"text": "לוחץ על העלאה", "step": True}, environ_base=LOCAL).get_json()["role"] == "step"
    rows = c.get("/assistant/messages?after=1", environ_base=LOCAL).get_json()["messages"]
    assert [(r["n"], r["role"]) for r in rows] == [(2, "assistant"), (3, "step")]


def test_pause_and_play_are_kept_and_logged_as_events(client):
    c, _ = client
    assert c.post("/assistant/state", json={"paused": True}, environ_base=LOCAL).get_json() == {"paused": True}
    data = c.get("/assistant/messages", environ_base=LOCAL).get_json()
    assert data["paused"] is True and data["messages"][-1] == {**data["messages"][-1], "role": "control", "text": "עצור"}
    c.post("/assistant/state", json={"paused": False}, environ_base=LOCAL)
    assert c.get("/assistant/state", environ_base=LOCAL).get_json() == {"paused": False}
    assert c.get("/assistant/messages", environ_base=LOCAL).get_json()["messages"][-1]["text"] == "המשך"


def test_empty_or_too_long_message_is_refused(client):
    c, _ = client
    assert c.post("/assistant/message", json={"text": "  "}, environ_base=LOCAL).status_code == 400
    assert c.post("/assistant/message", json={"text": "א" * 5000}, environ_base=LOCAL).status_code == 400


def test_only_from_this_computer(client):
    c, _ = client
    other = {"REMOTE_ADDR": "10.0.0.7"}
    assert c.get("/assistant/messages", environ_base=other).status_code == 403
    assert c.post("/assistant/message", json={"text": "שלום"}, environ_base=other).status_code == 403
    assert c.post("/assistant/state", json={"paused": True}, environ_base=other).status_code == 403


class _FakeStream:
    def __init__(self):
        self.closed = False

    def stop(self):
        pass

    def close(self):
        self.closed = True


def _recorder(transcribe=lambda wav: "תדגים לי תמלול"):
    import numpy as np
    captured = {}

    def open_stream(callback):
        captured["callback"] = callback
        captured["stream"] = _FakeStream()
        return captured["stream"]

    sent = []

    def fake_transcribe(wav):
        sent.append(wav)
        return transcribe(wav)

    return la.Recorder(open_stream=open_stream, transcribe=fake_transcribe), captured, sent, np


def test_recording_is_transcribed_and_the_microphone_is_released():
    rec, captured, sent, np = _recorder()
    rec.start()
    assert rec.status()["recording"] is True
    captured["callback"](0.3 * np.sin(np.linspace(0, 400, la.SAMPLE_RATE)))     # שנייה של קול
    assert rec.status()["level"] > 0
    out = rec.stop()
    assert out == {"text": "תדגים לי תמלול", "seconds": 1.0}
    assert captured["stream"].closed and rec.status()["recording"] is False
    assert sent[0][:4] == b"RIFF"                                                # נשלח קובץ שמע תקין


def test_silence_or_a_tap_is_not_sent_to_transcription():
    rec, captured, sent, np = _recorder()
    rec.start()
    captured["callback"](np.zeros(la.SAMPLE_RATE))                              # שקט
    assert rec.stop()["text"] == ""
    rec.start()
    captured["callback"](0.5 * np.ones(la.SAMPLE_RATE // 10))                    # עשירית שנייה
    assert rec.stop()["text"] == ""
    assert sent == []


def test_record_routes(tmp_path):
    from flask import Flask
    rec, captured, sent, np = _recorder()
    app = Flask(__name__)
    la.register_assistant_routes(app, allowed=lambda req: req.remote_addr == "127.0.0.1", store=str(tmp_path), recorder=rec)
    c = app.test_client()
    assert c.post("/assistant/record", json={"action": "start"}, environ_base=LOCAL).get_json() == {"recording": True}
    captured["callback"](0.3 * np.sin(np.linspace(0, 400, la.SAMPLE_RATE)))
    assert c.post("/assistant/record", json={"action": "stop"}, environ_base=LOCAL).get_json()["text"] == "תדגים לי תמלול"
    assert c.post("/assistant/record", json={"action": "start"}, environ_base={"REMOTE_ADDR": "10.0.0.7"}).status_code == 403


def test_no_microphone_gives_a_clear_error(tmp_path):
    from flask import Flask
    def no_mic(callback):
        raise OSError("אין התקן קלט")
    app = Flask(__name__)
    la.register_assistant_routes(app, allowed=lambda req: True, store=str(tmp_path), recorder=la.Recorder(open_stream=no_mic))
    response = app.test_client().post("/assistant/record", json={"action": "start"})
    assert response.status_code == 500 and "ההקלטה נכשלה" in response.get_json()["error"]
