# -*- coding: utf-8 -*-
"""בדיקות למרכז הבדיקות בשרת הראשי (lab_routes): שומר המחשב המקומי, הדפים, זהות המספרים מול הכלים
הקיימים, ויומן ההכרעות עם ביטול וביצוע שוב — על תיקיית תיקונים זמנית בלבד (לא נוגעים בהכרעות האמיתיות)."""
import hashlib
import glob
import io
import json
import os
import sys

import pytest
from flask import Flask

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "scripts", "lab")):
    if p not in sys.path:
        sys.path.insert(0, p)

import lab_routes  # noqa: E402

REAL_REFS = os.path.join(ROOT, "benchmark_private", "references")
BP = os.path.join(ROOT, "benchmark_private")

# בדיקות שילוב: מספרים מדויקים מול נתוני המבחן האמיתיים, שיש רק במחשב (בגיטהאב אין benchmark_private).
# הן רצות במחשב, ובגיטהאב מדלגות. בדיקות של התנהגות (ביטול, ביצוע שוב, ספירה ברקע) רצות בכל מקום,
# על קטעים קטנים שנבנים בתיקייה זמנית (synthetic_plain למטה).
needs_zilberman = pytest.mark.skipif(not os.path.exists(os.path.join(BP, "zilberman", "השוואה.json")),
                                     reason="אין את נתוני שיעור זילברמן במחשב הזה")
needs_gemara = pytest.mark.skipif(not os.path.exists(os.path.join(BP, "daf-yomi-unseen", "unseen_166834.txt")),
                                  reason="אין את שיעורי הגמרא (3 דקות) במחשב הזה")


def client(allowed=True):
    app = Flask(__name__)
    lab_routes.register_lab_routes(app, allowed=lambda req: allowed)
    return app.test_client()


def tree_hash(root):
    h = hashlib.sha1()
    for path in sorted(glob.glob(os.path.join(root, "**", "*"), recursive=True)):
        if os.path.isfile(path):
            h.update(path.encode("utf-8"))
            with open(path, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


# ------------------------------------------------------------ שומר
def test_only_this_computer():
    c = client(allowed=False)
    for url in ["/lab/", "/lab/sets/", "/lab/prompts/", "/lab/history/", "/lab/api/home", "/lab/static/lab-theme.css",
                "/lab/queue/", "/lab/phone/", "/lab/api/nav",
                "/lab/item/zilberman/lesson/", "/lab/api/prompts/state"]:
        assert c.get(url).status_code == 403, url
    assert c.post("/lab/api/ext/ref/decide", json={}).status_code == 403
    assert c.post("/lab/api/prompts/run", json={}).status_code == 403


def test_post_must_be_json():
    c = client()
    r = c.post("/lab/api/ext/ref/decide", data="decision=theirs", content_type="application/x-www-form-urlencoded")
    assert r.status_code == 415
    assert c.post("/lab/api/ext/nothing", json={"set": "zilberman"}).status_code == 404


# ------------------------------------------------------------ דפים
@pytest.mark.parametrize("url,view", [("/lab/", "home"), ("/lab/sets/", "sets"), ("/lab/sets/zilberman/", "set"),
                                      ("/lab/item/zilberman/lesson/", "item"), ("/lab/prompts/", "prompts"),
                                      ("/lab/history/", "history"), ("/lab/queue/", "queue"), ("/lab/phone/", "phone"),
                                      ("/lab/item/daf-yomi-test24/" + "x", None)])
def test_pages_render(url, view):
    c = client()
    if view is None:                                      # הקלטה שלא קיימת
        assert c.get(url + "/").status_code == 404
        return
    r = c.get(url)
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert f'data-view="{view}"' in html and "/lab/static/lab-theme.js" in html and "lab-shell.js" in html
    assert 'id="side"' in html and 'class="lab-skel' in html and "טוען" not in html     # שלד מיד, בלי "טוען"
    assert 'dataset.side = "rail"' in html.split("</head>")[0]                             # מצב הסרגל לפני הציור הראשון
    assert c.get("/lab").status_code in (301, 308)


def test_static_and_unknown():
    c = client()
    for name in ["lab-theme.css", "lab-theme.js", "lab-pages.css", "lab-shell.js", "lab-home.js", "lab-sets.js",
                 "lab-item.js", "lab-prompts.js", "lab-history.js", "lab-player.js", "lab-queue.js"]:
        assert c.get("/lab/static/" + name).status_code == 200, name
    assert c.get("/lab/static/../lab_routes.py").status_code == 404
    assert c.get("/lab/sets/no-such-set/").status_code == 404


# ------------------------------------------------------------ זהות המספרים
@needs_zilberman
def test_board_parity_with_external_compare_and_prompt_lab():
    import external_compare as ec
    import prompt_lab
    c = client()
    got = c.get("/lab/api/board/zilberman/lesson").get_json()
    want = ec.board("zilberman", "lesson")
    assert got["words"] == want["words"]
    assert [(r["name"], r["correct"], r["words"]) for r in got["rows"]] == [(r["name"], r["correct"], r["words"]) for r in want["rows"]]
    assert got["holders"] == want["holders"]
    rec = prompt_lab.record_run()
    hold = got["holders"]["מנוע + תיקון"]
    assert (hold["correct"], got["words"]) == (rec["score"]["correct"], rec["score"]["known"])
    state = c.get("/lab/api/prompts/state").get_json()
    assert state["record"]["correct"] == hold["correct"] and state["record"]["known"] == got["words"]


@needs_gemara
def test_board_parity_gemara_3min():
    import external_compare as ec
    c = client()
    got = c.get("/lab/api/board/gemara-3min/unseen_166834").get_json()
    want = {r["name"]: (r["correct"], r["words"]) for r in ec.board("gemara-3min", "unseen_166834")["rows"]}
    assert {r["name"]: (r["correct"], r["words"]) for r in got["rows"]} == want
    assert want["שרת-מהיר"] == (356, 409)


@needs_zilberman
def test_home_and_history_shape():
    c = client()
    home = c.get("/lab/api/home").get_json()
    zil = next(s for s in home["sets"] if s["set"] == "zilberman")
    assert zil["source"] == "live" and zil["tracks"]["מנוע + תיקון"]["clean"]["words"] == zil["words"]
    assert all("decided" in p and "total" in p for p in home["listen"])
    assert "spent_today" in home["spend"]
    hist = c.get("/lab/api/history").get_json()
    assert hist["measurements"] and hist["lessons"]
    assert {m["verdict"] for m in hist["measurements"]} <= {"מדידה ראשונה", "שיא חדש", "שווה לשיא", "בתוך הרעש", "מתחת לשיא",
                                                            "לא נספר", "בלי ציון"}


@needs_zilberman
def test_nav_tree_for_sidebar():
    import external_compare as ec
    c = client()
    nav = c.get("/lab/api/nav").get_json()
    sets = {s["set"]: s for s in nav["sets"]}
    assert set(ec.SETS) <= set(sets) and "daf-yomi-test24" in sets
    zil = sets["zilberman"]["items"][0]
    assert zil["href"] == "/lab/item/zilberman/lesson/" and zil["listen"]["total"] >= zil["listen"]["decided"] >= 0
    assert zil["record"] and 0 < zil["record"]["percent"] <= 100
    assert all(it["href"].startswith("/lab/item/") for s in nav["sets"] for it in s["items"])
    assert "total" in nav["queue"] and nav["quiz"] == "/lab/quiz/"
    home = c.get("/lab/api/home").get_json()
    assert "total" in home["queue"] and isinstance(home["queue"]["items"], list)


@needs_zilberman
def test_memo_hits_and_item_meta_not_mutated():
    import hub
    c = client()
    first = c.get("/lab/api/item/zilberman/lesson").get_json()
    hits = hub.MEMO_STATS["hit"]
    again = c.get("/lab/api/item/zilberman/lesson").get_json()
    assert again == first and hub.MEMO_STATS["hit"] > hits                    # מהזיכרון, אותה תשובה
    assert all("path" not in f for f in first["listen"])
    assert all("path" in f for f in hub.item_meta("zilberman", "lesson")["listen"])   # העותק שבזיכרון לא נפגע
    b1 = c.get("/lab/api/board/zilberman/lesson").get_json()
    assert c.get("/lab/api/board/zilberman/lesson").get_json() == b1
    e1 = c.get("/lab/api/ext/item?set=zilberman&item=lesson").get_json()
    assert e1["ref"]["version"] == b1["ruler"]["version"]


def test_memo_invalidated_by_decision(temp_refs, synthetic_plain):
    """הכרעה (בתיקייה זמנית) משנה את החותמת — הלוח והנתונים נספרים מחדש, ולא מוגשים מהזיכרון הישן."""
    import external_compare as ec
    import decisions
    import hub
    clip = ec.list_items("plain-30")[2]["id"]
    c = client()
    before = c.get(f"/lab/api/board/plain-30/{clip}").get_json()
    ext_before = c.get(f"/lab/api/ext/item?set=plain-30&item={clip}").get_json()
    stamp = hub.item_stamp("plain-30", clip)
    r = c.post("/lab/api/ext/ref/decide", json={"set": "plain-30", "item": clip, "session": "t", "decision": "typed",
                                                 "ref_start": 0, "ref_end": 1, "new": "מילהשלאקיימת"})
    assert r.status_code == 200, r.get_json()
    decisions.wait_idle("plain-30", clip)
    assert hub.item_stamp("plain-30", clip) != stamp
    after = c.get(f"/lab/api/board/plain-30/{clip}").get_json()
    want = ec.board("plain-30", clip)
    assert after["ruler"]["version"] == before["ruler"]["version"] + 1
    assert [(x["name"], x["correct"]) for x in after["rows"]] == [(x["name"], x["correct"]) for x in want["rows"]]
    ext_after = c.get(f"/lab/api/ext/item?set=plain-30&item={clip}").get_json()
    assert len(ext_after["ref"]["corrections"]) == len(ext_before["ref"]["corrections"]) + 1


def test_dry_run_never_saves():
    before = tree_hash(REAL_REFS)
    c = client()
    r = c.post("/lab/api/ext/ref/decide", json={"set": "zilberman", "item": "lesson", "dry_run": True,
                                                  "decision": "theirs", "ref_start": 0, "ref_end": 1, "new": "x"})
    assert r.status_code == 400
    assert c.post("/lab/api/ext/ref/undo", json={"set": "zilberman", "item": "lesson", "dry_run": True}).status_code == 400
    assert tree_hash(REAL_REFS) == before


# ------------------------------------------------------------ יומן ההכרעות, ביטול וביצוע שוב (תיקייה זמנית)
@pytest.fixture
def temp_refs(tmp_path, monkeypatch):
    import external_compare as ec
    import reference_corrections as rcorr
    before = tree_hash(REAL_REFS)
    monkeypatch.setattr(rcorr, "ROOT", str(tmp_path))
    monkeypatch.setattr(ec, "_log_open_sessions", lambda *a, **k: None)      # לא לכתוב ביומן הלקחים האמיתי
    import decisions
    monkeypatch.setattr(decisions, "DEBOUNCE", 0.2)
    decisions._BASE.clear()
    yield tmp_path
    for key in list(decisions._JOBS):                                          # הספירה ברקע מסתיימת בתוך התיקייה הזמנית
        decisions.wait_idle(*key)
    decisions._JOBS.clear()
    decisions._BASE.clear()
    assert tree_hash(REAL_REFS) == before                                     # ההכרעות האמיתיות לא נגעו


@pytest.fixture
def synthetic_plain(tmp_path, monkeypatch):
    """שלושה קטעים קצרים של עברית רגילה והרצה שמורה אחת, באותו מבנה כמו benchmark_private/approved ו-server-checks.
    כך בדיקות ההתנהגות של יומן ההכרעות רצות גם בגיטהאב, ולא רק במחשב שיש בו את 30 הקטעים."""
    import external_compare as ec
    bench, bp = tmp_path / "approved", tmp_path / "bp"
    (bp / "server-checks").mkdir(parents=True)
    bench.mkdir()
    texts = {"קטע-א": "הוא הלך הביתה מוקדם היום", "קטע-ב": "היא אמרה שהיא תגיע מחר בבוקר",
             "קטע-ג": "המורה הסבירה את השיעור לכל הכיתה"}
    for name, text in texts.items():
        (bench / f"{name}.json").write_text(json.dumps({"name": name, "text": text, "audio": name + ".wav",
                                                         "seconds": 3.0}, ensure_ascii=False), encoding="utf-8")
    heard = {"קטע-א": "הוא הלך הביתה מוקדם", "קטע-ב": "היא אמרה שהיא תגיע מחר בבוקר",
             "קטע-ג": "המורה הסביר את השיעור לכל הכיתה"}
    (bp / "server-checks" / "בדיקה.json").write_text(json.dumps(
        {"clips": [{"name": n, "text": t, "correct": 0} for n, t in heard.items()]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(ec.rc, "BENCH_DIR", str(bench))
    monkeypatch.setattr(ec, "BP", str(bp))
    return list(texts)


def test_undo_redo_and_log(temp_refs, synthetic_plain):
    import external_compare as ec
    import decisions
    clip = ec.list_items("plain-30")[1]["id"]
    c = client()
    base = {"set": "plain-30", "item": clip, "session": "t"}
    r = c.post("/lab/api/ext/ref/decide", json={**base, "decision": "typed", "ref_start": 0, "ref_end": 1, "new": "מילה"})
    assert r.status_code == 200, r.get_json()
    first = r.get_json()
    cid = first["entry"]["id"]
    assert first["stack"]["can_undo"] and not first["stack"]["can_redo"]
    assert [x["id"] for x in first["corrections"]] == [cid]
    # ודאות, ואז ביטול של הוודאות
    r = c.post("/lab/api/ext/ref/certain", json={**base, "id": cid, "certain": True})
    assert r.get_json()["corrections"][0]["certain"] is True
    r = c.post("/lab/api/ext/ref/undo", json=base).get_json()
    assert r["corrections"][0]["certain"] is False and r["stack"]["can_redo"]
    # ביטול ההכרעה עצמה — הסרגל חוזר למקור, ונספר מחדש
    r = c.post("/lab/api/ext/ref/undo", json=base).get_json()
    assert r["corrections"] == [] and r["rescoring"] and not r["stack"]["can_undo"]
    # ביצוע שוב — אותה החלטה בדיוק (אותו מזהה)
    r = c.post("/lab/api/ext/ref/redo", json=base).get_json()
    assert [x["id"] for x in r["corrections"]] == [cid] and r["stack"]["can_redo"]
    # החלטה חדשה מרוקנת את ערימת "בצע שוב"
    r = c.post("/lab/api/ext/ref/decide", json={**base, "decision": "unclear", "ref_start": 0, "ref_end": 1}).get_json()
    assert r["stack"]["can_undo"] and not r["stack"]["can_redo"]
    assert c.post("/lab/api/ext/ref/redo", json=base).status_code == 400
    # היומן: רק מוסיפים, כל פעולה בשורה
    log = c.get(f"/lab/api/ext/ref/log?set=plain-30&item={clip}").get_json()
    assert [e["action"] for e in log["entries"]][::-1] == ["decide", "certain", "undo", "undo", "redo", "decide"]
    path = decisions.log_path("plain-30", clip)
    assert len(io.open(path, encoding="utf-8").read().splitlines()) == 6
    first_line = json.loads(io.open(path, encoding="utf-8").readline())
    assert first_line["action"] == "decide" and first_line["version_before"] == 0 and first_line["version_after"] == 1
    assert first_line["span"] == {"ref_start": 0, "ref_end": 1, "spot": None}


def test_undo_refuses_when_place_changed(temp_refs, synthetic_plain):
    import external_compare as ec
    import reference_corrections as rcorr
    clip = ec.list_items("plain-30")[1]["id"]
    c = client()
    base = {"set": "plain-30", "item": clip}
    cid = c.post("/lab/api/ext/ref/decide", json={**base, "decision": "typed", "ref_start": 0, "ref_end": 1, "new": "א"}).get_json()["entry"]["id"]
    rcorr.decide("plain-30", clip, None, cid)                 # מישהו אחר ביטל בינתיים (בלי היומן)
    r = c.post("/lab/api/ext/ref/undo", json=base)
    assert r.status_code == 400 and "השתנתה" in r.get_json()["error"]


def test_fast_decision_and_background_rescore_equal_full(temp_refs, synthetic_plain, monkeypatch):
    """ההחלטה חוזרת מהר; הספירה ברקע (אחרי כמה החלטות) נותנת בדיוק את הלוח של ספירה מלאה."""
    import time
    import external_compare as ec
    import decisions
    clip = ec.list_items("plain-30")[2]["id"]
    c = client()
    base = {"set": "plain-30", "item": clip, "session": "t"}
    c.get(f"/lab/api/ext/item?set=plain-30&item={clip}")                       # מכין את הסרגל המקורי, כמו פתיחת הדף
    times = []
    for i, (s, e, new) in enumerate([(0, 1, "א"), (1, 2, "ב"), (2, 3, "ג")]):
        t = time.perf_counter()
        r = c.post("/lab/api/ext/ref/decide", json={**base, "decision": "typed", "ref_start": s, "ref_end": e, "new": new})
        times.append(time.perf_counter() - t)
        assert r.status_code == 200 and r.get_json()["rescoring"]
    st = decisions.wait_idle("plain-30", clip)
    assert st["ready"] and st["version"] == 3
    want = ec.board("plain-30", clip)
    got = c.get(f"/lab/api/board/plain-30/{clip}").get_json()
    assert [(x["name"], x["correct"], x["words"]) for x in got["rows"]] == [(x["name"], x["correct"], x["words"]) for x in want["rows"]]
    assert st["last"]["board_after"]["rows"] == want["rows"]
    # הלוח "לפני" הוא של לפני כל הסבב (שלוש ההחלטות), נספר מול הסרגל בלי התיקונים
    assert st["last"]["board_before"]["rows"] == ec.board("plain-30", clip, corrections={clip: []})["rows"]
    assert max(times) < 0.5, times


@needs_zilberman
def test_surface_kept_for_display_only(temp_refs):
    """נוסח שזהה לסרגל בספירה אבל שונה בכתיב: "הסרגל אושר", והכתיב נשמר לתצוגה."""
    c = client()
    import external_compare as ec
    sc = ec.Scorer("zilberman", "lesson")
    i = next(k for k, w in enumerate(sc.base_ref) if w == "ברמא")
    r = c.post("/lab/api/ext/ref/decide", json={"set": "zilberman", "item": "lesson", "decision": "word",
                                                  "ref_start": i, "ref_end": i + 1, "new": 'ברמ"א!'}).get_json()
    e = r["entry"]
    assert e["confirmed"] is True and e["surface"] == 'ברמ"א!' and e["old"] == sc.base_show[i]


# ------------------------------------------------------------ הבדיקה בטלפון: רק מהרשת הפרטית, ורק נתיבי הבדיקה (09.12.2026)
PHONE = {"X-Chai-Remote-Addr": "100.101.7.8"}                 # כך שרת האתר מסמן בקשה מהטלפון ברשת הפרטית


def test_phone_quiz_allowed_from_private_network_only():
    c = client(allowed=False)                                  # "לא מהמחשב הזה" — כמו כל בקשה שעוברת דרך שרת האתר
    for url in ["/lab/quiz/", "/lab/quiz/zilberman/lesson/", "/lab/static/lab-quiz.js", "/lab/static/lab-theme.css",
                "/lab/api/quiz/sync/zilberman/lesson"]:
        assert c.get(url, headers=PHONE).status_code == 200, url
    # כל השאר — רק מהמחשב הזה, גם מהרשת הפרטית
    for url in ["/lab/", "/lab/sets/", "/lab/api/home", "/lab/api/prompts/state", "/lab/item/zilberman/lesson/",
                "/lab/api/ext/ref/log?set=zilberman&item=lesson"]:
        assert c.get(url, headers=PHONE).status_code == 403, url
    # הרצות של מעבדת ההנחיות (עולות כסף) והחלטות בדף ההקלטה — אסור מהרשת הפרטית
    for url in ["/lab/api/prompts/run", "/lab/api/prompts/check-before", "/lab/api/ext/ref/decide"]:
        assert c.post(url, json={"x": 1}, headers=PHONE).status_code == 403, url


@pytest.mark.parametrize("headers", [
    {"X-Chai-Remote-Addr": "192.168.1.20"},                        # הרשת הביתית הרגילה
    {"X-Chai-Remote-Addr": "8.8.8.8"},                             # האינטרנט
    {},                                                            # בלי סימון
    {**PHONE, "Cf-Ray": "abc"},                                    # דרך מנהרה לאינטרנט
    {**PHONE, "Tailscale-Funnel-Request": "?1"},                   # "פתיחה לכולם" של הרשת הפרטית
    {**PHONE, "Origin": "https://evil.example"},                   # דף זר
])
def test_phone_quiz_refused_outside_private_network(headers):
    c = client(allowed=False)
    assert c.get("/lab/quiz/", headers=headers).status_code == 403
    assert c.post("/lab/api/quiz/decide", json={"set": "zilberman"}, headers=headers).status_code == 403


def test_direct_tailnet_address_allowed_but_lan_is_not():
    c = client(allowed=False)
    ok = c.get("/lab/quiz/", environ_base={"REMOTE_ADDR": "100.90.1.2"}, headers={"Host": "yt.taild6ea03.ts.net"})
    assert ok.status_code == 200
    lan = c.get("/lab/quiz/", environ_base={"REMOTE_ADDR": "192.168.1.9"}, headers={"Host": "192.168.1.5:3000"})
    assert lan.status_code == 403


def test_quiz_pages_render_for_phone_with_relative_urls():
    c = client()
    home = c.get("/lab/quiz/").get_data(as_text=True)
    assert 'viewport-fit=cover' in home and 'dir="rtl"' in home and 'lang="he"' in home
    assert 'src="../static/lab-quiz.js?v=' in home and "/lab/static/" not in home      # כתובות יחסיות בלבד
    item = c.get("/lab/quiz/zilberman/lesson/").get_data(as_text=True)
    assert 'src="../../../static/lab-player.js?v=' in item
    assert c.get("/lab/quiz/no-such/x/").status_code == 404
    for name in ["lab-quiz.js", "lab-quiz.css", "quiz.html"]:
        assert c.get("/lab/static/" + name).status_code == 200, name
    css = c.get("/lab/static/lab-quiz.css").get_data(as_text=True)
    assert "safe-area-inset-bottom" in css and "min-height:60px" in css


def test_quiz_post_validation():
    c = client()
    assert c.post("/lab/api/quiz/decide", data="x=1", content_type="application/x-www-form-urlencoded").status_code == 415
    assert c.post("/lab/api/quiz/nothing", json={"a": 1}).status_code == 404
    assert c.post("/lab/api/quiz/decide", json={"set": "plain-30", "item": "all", "id": "r:1-2"}).status_code == 404
    r = c.post("/lab/api/quiz/decide", json={"set": "zilberman", "item": "lesson", "id": "bad", "answer": {"text": "x"}})
    assert r.status_code == 400


def test_listen_stamp_ignores_save_time_only(tmp_path, monkeypatch):
    """דף השמיעה שומר מחדש את שעת השמירה בכל פתיחה — זה לא מבטל את הלוחות שבזיכרון; הכרעה אמיתית כן."""
    import time
    import hub
    monkeypatch.setattr(hub, "BP", str(tmp_path))
    folder = tmp_path / "x"
    folder.mkdir()
    state = folder / hub.LISTEN_STATE

    def write(data):
        state.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        t = time.time() + len(json.dumps(data))
        os.utime(state, (t, t))
    write({"decisions": {"1": "a"}, "saved_at": "2026-12-08 10:00:00"})
    s1 = hub.listen_stamp()
    write({"decisions": {"1": "a"}, "saved_at": "2026-12-08 11:00:00"})
    assert hub.listen_stamp() == s1
    write({"decisions": {"1": "b"}, "saved_at": "2026-12-08 11:00:00"})
    assert hub.listen_stamp() != s1
