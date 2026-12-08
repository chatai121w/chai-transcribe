# -*- coding: utf-8 -*-
"""מרכז הבדיקות בשרת הראשי: כתובת אחת ומראה אחד לכל הבדיקות (08.12.2026).

    /lab/                              ראשי: השיאים של כל מבחן, מה מחכה לשמיעה, ניסויים אחרונים, הוצאה היום
    /lab/sets/  /lab/sets/<מבחן>/       המבחנים וההקלטות
    /lab/item/<מבחן>/<הקלטה>/           דף ההקלטה: שמיעה והכרעה, דירוג, הכרעות על הסרגל, הוספת נוסח,
                                       השוואה לפי בחירה, פרטים
    /lab/prompts/                      מעבדת ההנחיות (ניסוי בזילברמן, אישור בהקלטה אחרת)
    /lab/history/                      יומן המדידות ויומן הלקחים
    /lab/static/...                    מערכת העיצוב (scripts/lab/static)

אין כאן ספירה. נקודות הנתונים קוראות לאותן פונקציות שהשרתים הישנים השתמשו בהן:
    scripts/lab/ext_api.py      (השוואה חיצונית ותיקוני סרגל — external_compare, reference_corrections)
    scripts/lab/prompt_api.py   (מעבדת ההנחיות — prompt_lab)
    scripts/lab/hub.py          (הדף הראשי, הלוחות וההיסטוריה — registry, record_judge, regression_check)

רק מהמחשב הזה (אותה בדיקה כמו בדפי השמיעה), ובקשות שליחה רק כג'ייסון.
"""
from __future__ import annotations

import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LAB_DIR = os.path.join(ROOT, "scripts", "lab")
STATIC = os.path.join(LAB_DIR, "static")
SHELL = os.path.join(STATIC, "lab.html")
for _p in (LAB_DIR, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

VIEWS = {
    "home": ("ראשי", ["lab-home.js"]),
    "sets": ("מבחנים", ["lab-sets.js"]),
    "set": ("מבחן", ["lab-sets.js"]),
    "item": ("הקלטה", ["lab-player.js", "lab-item.js"]),
    "prompts": ("הנחיות", ["lab-prompts.js"]),
    "history": ("היסטוריה", ["lab-history.js"]),
}


def render_shell(view: str) -> str:
    title, scripts = VIEWS[view]
    with io.open(SHELL, encoding="utf-8") as fh:
        html = fh.read()
    def ver(name: str) -> str:              # גרסה לפי זמן השינוי: הדפדפן לא משתמש בעותק ישן אחרי עדכון
        try:
            return str(int(os.path.getmtime(os.path.join(STATIC, name))))
        except OSError:
            return "0"
    tags = "\n".join(f'<script src="/lab/static/{s}?v={ver(s)}"></script>' for s in scripts)
    for name in ("lab-theme.css", "lab-pages.css", "lab-theme.js", "lab-shell.js"):
        html = html.replace(f'/lab/static/{name}"', f'/lab/static/{name}?v={ver(name)}"')
    return html.replace("__VIEW__", view).replace("__TITLE__", title).replace("<!--__SCRIPTS__-->", tags)


def create_blueprint(allowed):
    from flask import Blueprint, Response, jsonify, request, send_file, send_from_directory

    import ext_api
    import hub
    import prompt_api

    bp = Blueprint("lab", __name__)

    def err(code: int, message: str):
        return jsonify({"error": message}), code

    @bp.before_request
    def guard():
        if not allowed(request):
            return err(403, "מרכז הבדיקות זמין רק מהמחשב הזה עצמו.")
        if request.method == "POST" and "application/json" not in (request.headers.get("Content-Type") or ""):
            return err(415, "רק בקשה מסוג ג'ייסון")
        return None

    def page(view: str):
        resp = Response(render_shell(view), mimetype="text/html")
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        return resp

    # ------------------------------------------------------------ דפים
    @bp.route("/lab/")                        # /lab בלי לוכסן — Flask מפנה לכאן לבד
    def home_page():
        return page("home")

    @bp.route("/lab/sets/")
    def sets_page():
        return page("sets")

    @bp.route("/lab/sets/<set_id>/")
    def set_page(set_id):
        try:
            hub.items_of(set_id)
        except KeyError:
            return err(404, "אין מבחן כזה")
        return page("set")

    @bp.route("/lab/item/<set_id>/<item_id>/")
    def item_page(set_id, item_id):
        try:
            hub.item_meta(set_id, item_id)
        except KeyError:
            return err(404, "אין הקלטה כזאת במבחן")
        return page("item")

    @bp.route("/lab/prompts/")
    def prompts_page():
        return page("prompts")

    @bp.route("/lab/history/")
    def history_page():
        return page("history")

    @bp.route("/lab/static/<path:filename>")
    def static_file(filename):
        resp = send_from_directory(STATIC, filename, max_age=0)
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @bp.route("/lab/audio/<set_id>/<item_id>")
    def audio(set_id, item_id):
        try:
            path, name = ext_api.audio_file(set_id, item_id)
        except KeyError as e:
            return err(404, str(e).strip("'"))
        download = "download" in request.args
        return send_file(path, conditional=True, as_attachment=download, download_name=name)

    # ------------------------------------------------------------ נתונים: מרכז הבדיקות
    def safe(fn, *args):
        try:
            return jsonify(fn(*args))
        except KeyError as e:
            return err(404, str(e).strip("'") or "לא נמצא")
        except ValueError as e:
            return err(400, str(e))

    @bp.route("/lab/api/home")
    def api_home():
        return safe(hub.home)

    @bp.route("/lab/api/sets")
    def api_sets():
        import external_compare as ec
        import registry as reg
        out = [{"set": s, "title": hub.set_title(s), "source": "registry", "items": len(hub.registry().items_of(s)),
                "page_set": hub.EC_OF_SET.get(s)} for s in reg.SETS]
        out += [{"set": s, "title": ec.SETS[s]["title"], "source": "pages", "items": len(ec.list_items(s)),
                 "about": ec.SETS[s]["about"]} for s in ec.SETS]
        return jsonify(out)

    @bp.route("/lab/api/set/<set_id>")
    def api_set(set_id):
        return safe(hub.set_payload, set_id)

    @bp.route("/lab/api/item/<set_id>/<item_id>")
    def api_item(set_id, item_id):
        def meta(s, i):
            d = hub.item_meta(s, i)
            for f in d["listen"]:
                f.pop("path", None)
            return d
        return safe(meta, set_id, item_id)

    @bp.route("/lab/api/board/<set_id>/<item_id>")
    def api_board(set_id, item_id):
        return safe(hub.board, set_id, item_id)

    @bp.route("/lab/api/history")
    def api_history():
        return safe(hub.history)

    # ------------------------------------------------------------ נתונים: השוואה חיצונית ותיקוני סרגל
    @bp.route("/lab/api/ext/item")
    def ext_item():
        return safe(ext_api.item_payload, request.args.get("set", ""), request.args.get("item", ""))

    @bp.route("/lab/api/ext/ref")
    def ext_ref():
        return safe(ext_api.ref_status, request.args.get("set", ""), request.args.get("item", ""))

    @bp.route("/lab/api/ext/ref/log")
    def ext_ref_log():
        return safe(ext_api.ref_log, request.args.get("set", ""), request.args.get("item", ""))

    @bp.route("/lab/api/ext/ref/rescore")
    def ext_ref_rescore():
        return safe(ext_api.ref_rescore, request.args.get("set", ""), request.args.get("item", ""))

    @bp.route("/lab/api/ext/history-entry")
    def ext_history_entry():
        return safe(ext_api.history_entry, request.args.get("set", ""), request.args.get("item", ""),
                    request.args.get("file", ""))

    @bp.route("/lab/api/ext/<path:sub>", methods=["POST"])
    def ext_post(sub):
        too_big = ext_api.check_size(sub, request.content_length or 0)
        if too_big:
            return err(413, too_big)
        body = request.get_json(silent=True)
        try:
            return jsonify(ext_api.post(sub, body))
        except ext_api.UnknownPath:
            return err(404, "לא נמצא")
        except (KeyError, ValueError) as e:
            return err(400, str(e).strip("'"))
        except Exception as e:  # noqa: BLE001 — תקלה מוחזרת לדף, לא מפילה את השרת
            return err(500, f"תקלה: {e}")

    # ------------------------------------------------------------ נתונים: מעבדת ההנחיות
    def reply(result):
        code, payload = result
        return jsonify(payload), code

    @bp.route("/lab/api/prompts/state")
    def prompts_state():
        return jsonify(prompt_api.state())

    @bp.route("/lab/api/prompts/status")
    def prompts_status():
        return jsonify(prompt_api.status())

    @bp.route("/lab/api/prompts/run")
    def prompts_view():
        return reply(prompt_api.view_run(request.args.get("id", ""), request.args.get("what", "")))

    @bp.route("/lab/api/prompts/targets")
    def prompts_targets():
        return reply(prompt_api.confirm_targets())

    @bp.route("/lab/api/prompts/bases")
    def prompts_bases():
        return reply(prompt_api.confirm_bases(request.args.get("set", ""), request.args.get("item", "")))

    @bp.route("/lab/api/prompts/<action>", methods=["POST"])
    def prompts_post(action):
        if (request.content_length or 0) <= 0 or request.content_length > prompt_api.MAX_BODY:
            return err(413, "הבקשה גדולה מדי")
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return err(400, "בקשה לא תקינה")
        if action == "check-before":
            return reply(prompt_api.check_before(body))
        if action == "run":
            return reply(prompt_api.start_run(body))
        if action == "mark":
            return reply(prompt_api.mark(body))
        return err(404, "לא נמצא")

    return bp


def register_lab_routes(app, allowed) -> None:
    """נרשם בשרת הראשי בדיוק כמו דפי השמיעה: allowed(request) — רק מהמחשב הזה."""
    app.register_blueprint(create_blueprint(allowed))
