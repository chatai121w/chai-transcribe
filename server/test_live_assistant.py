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
