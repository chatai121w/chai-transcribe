"""הטלפון כלוח ציור: בקשת צילום, שמירת התמונה, ציור מהטלפון, ו"תפיסה" חד-פעמית במחשב."""
import base64

import pytest
from flask import Flask

import assistant_phone as ap
import live_assistant as la

PHONE = {"REMOTE_ADDR": "10.0.0.23"}
LOCAL = {"REMOTE_ADDR": "127.0.0.1"}
JPEG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0fake-jpeg").decode()


@pytest.fixture()
def setup(tmp_path):
    app = Flask(__name__)
    la.register_assistant_routes(app, allowed=lambda req: req.remote_addr == "127.0.0.1", store=str(tmp_path),
                                 recorder=la.Recorder(live=False))
    return app.test_client(), ap.get_token(str(tmp_path))


def test_the_phone_asks_for_a_picture_and_the_computer_sees_the_request(setup):
    c, token = setup
    assert c.get("/assistant/messages", environ_base=LOCAL).get_json()["screenRequest"] == 0
    c.post("/assistant/phone/screen/request", json={"t": token}, environ_base=PHONE)
    assert c.get("/assistant/messages", environ_base=LOCAL).get_json()["screenRequest"] == 1


def test_the_computer_saves_the_picture_and_the_phone_gets_it(setup):
    c, token = setup
    saved = c.post("/assistant/screen", json={"image": JPEG, "width": 800, "height": 600, "page": "/text-editor",
                                              "scroll": {"x": 0, "y": 120}}, environ_base=LOCAL).get_json()
    assert saved["version"] == 1 and saved["scroll"]["y"] == 120
    meta = c.get(f"/assistant/phone/screen/meta?t={token}", environ_base=PHONE).get_json()
    assert meta["width"] == 800 and meta["page"] == "/text-editor"
    image = c.get(f"/assistant/phone/screen?t={token}", environ_base=PHONE)
    assert image.status_code == 200 and image.data.startswith(b"\xff\xd8")


def test_only_the_computer_saves_a_picture_and_only_with_the_code_the_phone_sees_it(setup):
    c, token = setup
    assert c.post("/assistant/screen", json={"image": JPEG}, environ_base=PHONE).status_code == 403
    c.post("/assistant/screen", json={"image": JPEG, "width": 1, "height": 1}, environ_base=LOCAL)
    assert c.get("/assistant/phone/screen", environ_base=PHONE).status_code == 403
    assert c.post("/assistant/screen", json={"image": "not an image"}, environ_base=LOCAL).status_code == 400


def test_a_drawing_from_the_phone_is_claimed_once(setup):
    c, token = setup
    sent = c.post("/assistant/phone/annotate", json={"t": token, "strokes": [[[10, 10], [50, 60]]], "note": "כאן",
                                                     "version": 1}, environ_base=PHONE).get_json()
    waiting = c.get("/assistant/messages", environ_base=LOCAL).get_json()["phoneAnnotation"]
    assert waiting == sent["id"]
    taken = c.post("/assistant/tablet/claim", json={"id": waiting}, environ_base=LOCAL)
    assert taken.status_code == 200 and taken.get_json()["note"] == "כאן"
    assert c.post("/assistant/tablet/claim", json={"id": waiting}, environ_base=LOCAL).status_code == 409   # לא פעמיים
    assert c.get("/assistant/messages", environ_base=LOCAL).get_json()["phoneAnnotation"] is None


def test_an_empty_or_huge_drawing_is_refused(setup):
    c, token = setup
    assert c.post("/assistant/phone/annotate", json={"t": token, "strokes": []}, environ_base=PHONE).status_code == 400
    huge = [[[i, i] for i in range(5000)]]
    assert c.post("/assistant/phone/annotate", json={"t": token, "strokes": huge}, environ_base=PHONE).status_code == 400
    assert c.post("/assistant/phone/annotate", json={"strokes": [[[1, 1]]]}, environ_base=PHONE).status_code == 403


def test_colored_lines_and_written_text_arrive_and_bad_colors_are_ignored(setup):
    c, token = setup
    c.post("/assistant/phone/annotate", json={"t": token, "version": 1,
        "strokes": [{"points": [[1, 1], [9, 9]], "color": "#E11D48", "width": 6}, {"points": [[2, 2], [3, 3]], "color": "red;x"}],
        "texts": [{"x": 40, "y": 50, "text": " להזיז לכאן ", "color": "#2563eb"}, {"x": 1, "y": 1, "text": "  "}]}, environ_base=PHONE)
    waiting = c.get("/assistant/messages", environ_base=LOCAL).get_json()["phoneAnnotation"]
    taken = c.post("/assistant/tablet/claim", json={"id": waiting}, environ_base=LOCAL).get_json()
    assert taken["strokes"][0] == {"points": [[1.0, 1.0], [9.0, 9.0]], "color": "#e11d48", "width": 6}
    assert taken["strokes"][1]["color"] == "#7c3aed"                     # צבע לא תקין — ברירת המחדל
    assert taken["texts"] == [{"x": 40.0, "y": 50.0, "text": "להזיז לכאן", "color": "#2563eb"}]


def test_text_alone_is_enough_to_send(setup):
    c, token = setup
    sent = c.post("/assistant/phone/annotate", json={"t": token, "strokes": [], "texts": [{"x": 1, "y": 2, "text": "כאן"}]},
                  environ_base=PHONE)
    assert sent.status_code == 200
