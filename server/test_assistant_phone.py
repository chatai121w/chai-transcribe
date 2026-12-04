"""בדיקות לדף ההכתבה בטלפון: בעיקר אבטחה — בלי קוד, מהאינטרנט או דרך מנהרה: לא נפתח."""
import pytest
from flask import Flask

import assistant_phone as ap
import live_assistant as la

PHONE = {"REMOTE_ADDR": "10.0.0.23"}


@pytest.fixture()
def setup(tmp_path):
    app = Flask(__name__)
    la.register_assistant_routes(app, allowed=lambda req: req.remote_addr == "127.0.0.1", store=str(tmp_path),
                                 recorder=la.Recorder(live=False))
    return app.test_client(), ap.get_token(str(tmp_path)), tmp_path


def test_the_phone_page_opens_only_with_the_secret_code(setup):
    c, token, _ = setup
    assert c.get(f"/assistant/phone?t={token}", environ_base=PHONE).status_code == 200
    assert "הכתבה לעוזר החי" in c.get(f"/assistant/phone?t={token}", environ_base=PHONE).get_data(as_text=True)
    assert c.get("/assistant/phone", environ_base=PHONE).status_code == 403
    assert c.get("/assistant/phone?t=wrong-code-wrong-code", environ_base=PHONE).status_code == 403


def test_not_from_the_internet_and_not_through_a_tunnel(setup):
    c, token, _ = setup
    assert c.get(f"/assistant/phone?t={token}", environ_base={"REMOTE_ADDR": "8.8.8.8"}).status_code == 403
    tunnel = c.get(f"/assistant/phone?t={token}", environ_base=PHONE, headers={"X-Forwarded-For": "1.2.3.4"})
    assert tunnel.status_code == 403
    assert c.get(f"/assistant/phone?t={token}", environ_base={"REMOTE_ADDR": "100.101.1.2"}).status_code == 200   # רשת פרטית


def test_dictation_reaches_the_computer_live_and_send_goes_to_the_log(setup):
    c, token, _ = setup
    c.post("/assistant/phone/draft", json={"t": token, "text": "תדגים לי"}, environ_base=PHONE)
    local = {"REMOTE_ADDR": "127.0.0.1"}
    assert c.get("/assistant/messages", environ_base=local).get_json()["phoneDraft"] == "תדגים לי"
    row = c.post("/assistant/phone/send", json={"t": token, "text": "תדגים לי תמלול"}, environ_base=PHONE).get_json()
    assert row["role"] == "user" and row["via"] == "phone"
    data = c.get("/assistant/messages", environ_base=local).get_json()
    assert data["phoneDraft"] == "" and data["messages"][-1]["text"] == "תדגים לי תמלול"
    assert c.get(f"/assistant/phone/messages?t={token}", environ_base=PHONE).get_json()["messages"][-1]["n"] == row["n"]


def test_draft_and_send_need_the_code(setup):
    c, _, _ = setup
    assert c.post("/assistant/phone/draft", json={"text": "x"}, environ_base=PHONE).status_code == 403
    assert c.post("/assistant/phone/send", json={"t": "no", "text": "x"}, environ_base=PHONE).status_code == 403
    assert c.get("/assistant/phone/messages", environ_base=PHONE).status_code == 403


def test_link_only_from_this_computer_and_a_new_code_cancels_the_old(setup):
    c, token, _ = setup
    assert c.get("/assistant/phone/link", environ_base=PHONE).status_code == 403
    link = c.get("/assistant/phone/link", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
    assert link["url"].endswith(f"/assistant/phone?t={token}") and link["qr"].startswith("<svg")
    fresh = c.post("/assistant/phone/link", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
    assert token not in fresh["url"]
    assert c.get(f"/assistant/phone?t={token}", environ_base=PHONE).status_code == 403          # הישן מת


def test_a_stale_draft_disappears():
    now = [0.0]
    draft = ap.PhoneDraft(clock=lambda: now[0])
    draft.set("מדבר")
    assert draft.current() == "מדבר"
    now[0] = ap.DRAFT_FRESH_SECONDS + 1
    assert draft.current() == ""


def test_private_addresses():
    assert ap.is_private_address("192.168.1.5") and ap.is_private_address("10.0.0.1") and ap.is_private_address("127.0.0.1")
    assert ap.is_private_address("100.64.0.1") and ap.is_private_address("::ffff:192.168.1.5")
    assert not ap.is_private_address("8.8.8.8") and not ap.is_private_address("") and not ap.is_private_address("abc")
