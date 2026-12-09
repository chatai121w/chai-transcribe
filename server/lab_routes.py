# -*- coding: utf-8 -*-
"""מרכז הבדיקות בשרת הראשי: כתובת אחת ומראה אחד לכל הבדיקות (08.12.2026).

    /lab/                              ראשי: השיאים של כל מבחן, מה מחכה לשמיעה, ניסויים אחרונים, הוצאה היום
    /lab/sets/  /lab/sets/<מבחן>/       המבחנים וההקלטות
    /lab/item/<מבחן>/<הקלטה>/           דף ההקלטה: שמיעה והכרעה, דירוג, הכרעות על הסרגל, הוספת נוסח,
                                       השוואה לפי בחירה, פרטים
    /lab/prompts/                      מעבדת ההנחיות (ניסוי בזילברמן, אישור בהקלטה אחרת)
    /lab/history/                      יומן המדידות ויומן הלקחים
    /lab/queue/  /lab/phone/            תור הבדיקה בכל ההקלטות; הבדיקה בטלפון (09.12.2026)

מעטפת אחת לכל הדפים (09.12.2026): סרגל צד קבוע מימין (/lab/api/nav — כל המבחנים וההקלטות, עם שיא, שמיעה ותור),
פס עליון דק עם מיקום ופעולות. החישובים הכבדים (לוחות, הדף הראשי, נתוני ההקלטה) נשמרים בזיכרון עם חותמת של
הקבצים שהם נבנים מהם (scripts/lab/hub.py: memo, item_stamp), ומתחממים ברקע כשהשרת עולה.
    /lab/static/...                    מערכת העיצוב (scripts/lab/static)

אין כאן ספירה. נקודות הנתונים קוראות לאותן פונקציות שהשרתים הישנים השתמשו בהן:
    scripts/lab/ext_api.py      (השוואה חיצונית ותיקוני סרגל — external_compare, reference_corrections)
    scripts/lab/prompt_api.py   (מעבדת ההנחיות — prompt_lab)
    scripts/lab/hub.py          (הדף הראשי, הלוחות וההיסטוריה — registry, record_judge, regression_check)

רק מהמחשב הזה (אותה בדיקה כמו בדפי השמיעה), ובקשות שליחה רק כג'ייסון.

חריג אחד (09.12.2026): הבדיקה בטלפון — /lab/quiz/ ונקודות הנתונים של תור הבדיקה, השמע ומערכת העיצוב —
זמינה גם מהרשת הפרטית (טייל-סקייל: https://<המחשב>.ts.net/whisper/lab/quiz/). לא מהאינטרנט, לא מהרשת הביתית
הרגילה, ובלי סימני מנהרה. כל השאר (ובמיוחד הרצות של מעבדת ההנחיות, שעולות כסף) — רק מהמחשב הזה.
"""
from __future__ import annotations

import io
import ipaddress
import os
import re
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
    "queue": ("תור בדיקה", ["lab-queue.js"]),
    "phone": ("בדיקה בטלפון", ["lab-queue.js"]),
    "scores": ("איזה מנוע צדק", ["lab-scores.js"]),
    "eleven": ("בדיקת אילבן-לאבס", ["lab-eleven.js"]),
    "flip": ("ניסוי היפוך עם גמיני", ["lab-flip.js"]),
    "keys": ("מפתחות גוגל", ["lab-keys.js"]),
}
QUIZ_PAGE = os.path.join(STATIC, "quiz.html")

# ------------------------------------------------------------ הרשת הפרטית (טייל-סקייל) — רק לבדיקה בטלפון
TAILNET = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
SITE_MARK = "X-Chai-Remote-Addr"          # שרת האתר (שער 8080) מסמן כך את כתובת המכשיר שפנה אליו
# כותרות של מנהרות לאינטרנט ושל "פתיחה לכולם" (Funnel). X-Forwarded-For לא מגיעה לכאן משרת האתר.
TUNNEL_HEADERS = ("Forwarded", "X-Forwarded-For", "X-Real-Ip", "Cf-Connecting-Ip", "Cf-Ray", "Cf-Visitor",
                  "Ngrok-Trace-Id", "Tailscale-Funnel-Request", "X-Forwarded-Host")
# מה מותר מהרשת הפרטית: דף הבדיקה, תור הבדיקה ותשובות, השמע ומערכת העיצוב. שום דבר אחר.
QUIZ_PATHS = re.compile(r"^/lab/(quiz/|api/queue/|api/quiz/|static/|audio/)")


def _ip(value):
    try:
        ip = ipaddress.ip_address(str(value or "").strip().split("%")[0].strip("[]"))
    except ValueError:
        return None
    return ip.ipv4_mapped if ip.version == 6 and ip.ipv4_mapped else ip


def in_tailnet(value) -> bool:
    ip = _ip(value)
    return bool(ip) and any(ip in net for net in TAILNET if ip.version == net.version)


def _host(value: str) -> str:
    name = (value or "").strip().lower()
    if "://" in name:
        name = name.split("://", 1)[1]
    name = name.split("/", 1)[0]
    if name.startswith("["):
        return name[1:].split("]", 1)[0]
    return name.rsplit(":", 1)[0] if name.count(":") == 1 else name


def private_network_ok(remote_addr, headers) -> bool:
    """בקשה מהרשת הפרטית (טייל-סקייל) בלבד:
    - בלי שום כותרת של מנהרה לאינטרנט או של פתיחה לכולם;
    - דרך שרת האתר במחשב (הכתובת שלו מקומית, והוא סימן את כתובת המכשיר) — והמכשיר ברשת הפרטית;
      או ישירות ממכשיר ברשת הפרטית;
    - הבקשה נשלחה לשם מקומי, לשם של המחשב ברשת הפרטית (.ts.net) או לכתובת ברשת הפרטית;
    - אם יש דף מקור — רק דף מהרשת הפרטית או מהמחשב עצמו."""
    if any(headers.get(h) for h in TUNNEL_HEADERS):
        return False
    remote = _ip(remote_addr)
    if remote is None:
        return False
    marked = (headers.get(SITE_MARK) or "").split(",")[-1].strip()
    if remote.is_loopback:
        if not in_tailnet(marked):
            return False
    elif marked or not in_tailnet(remote):
        return False
    host = _host(headers.get("Host", ""))
    if not (host in ("localhost", "127.0.0.1", "::1") or host.endswith(".ts.net") or in_tailnet(host)):
        return False
    origin = (headers.get("Origin") or "").strip()
    if origin:
        oh = _host(origin)
        if origin == "null" or not (oh in ("localhost", "127.0.0.1", "::1") or oh.endswith(".ts.net") or in_tailnet(oh)):
            return False
    return True


def render_quiz(depth: int) -> str:
    """דף הבדיקה בטלפון. כל הכתובות בו יחסיות (../static/...), כדי שיעבוד גם מאחורי /whisper (שרת האתר)."""
    up = "../" * depth
    with io.open(QUIZ_PAGE, encoding="utf-8") as fh:
        html = fh.read()

    def ver(name: str) -> str:
        try:
            return str(int(os.path.getmtime(os.path.join(STATIC, name))))
        except OSError:
            return "0"
    return re.sub(r"__LAB__static/([\w.-]+)", lambda m: f"{up}static/{m.group(1)}?v={ver(m.group(1))}", html)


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


def warm_up(delay: float = 4.0) -> None:
    """מחמם ברקע את החישובים הכבדים (הדף הראשי, סרגל הצד, הלוח ונתוני שיעור זילברמן), כדי שהכניסה הראשונה
    למרכז הבדיקות אחרי הפעלת השרת תהיה מהירה. קריאה בלבד — לא כותב שום קובץ."""
    import threading
    import time

    def run():
        time.sleep(delay)
        try:
            import check_queue
            import ext_api
            import hub
            for fn in (hub.home, hub.nav, lambda: hub.board("zilberman", "lesson"),
                       lambda: ext_api.item_payload_cached("zilberman", "lesson"),
                       lambda: hub.item_meta("zilberman", "lesson"), check_queue.overview):
                try:
                    fn()
                except Exception:  # noqa: BLE001 — חימום בלבד
                    pass
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=run, name="lab-warm", daemon=True).start()


def create_blueprint(allowed, private_allowed=None):
    """allowed(request): מהמחשב הזה. private_allowed(request): מהרשת הפרטית — רק לנתיבי הבדיקה בטלפון."""
    from flask import Blueprint, Response, g, jsonify, request, send_file, send_from_directory

    import check_queue
    import ext_api
    import hub
    import prompt_api

    if private_allowed is None:
        private_allowed = lambda req: private_network_ok(req.remote_addr, req.headers)   # noqa: E731

    bp = Blueprint("lab", __name__)

    def err(code: int, message: str):
        return jsonify({"error": message}), code

    @bp.before_request
    def guard():
        g.lab_via = "desktop"
        if not allowed(request):
            if not (QUIZ_PATHS.match(request.path) and private_allowed(request)):
                return err(403, "מרכז הבדיקות זמין רק מהמחשב הזה עצמו.")
            g.lab_via = "phone"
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

    @bp.route("/lab/queue/")
    def queue_page():
        return page("queue")

    @bp.route("/lab/phone/")
    def phone_page():
        return page("phone")

    @bp.route("/lab/scores/")
    def scores_page():
        return page("scores")

    @bp.route("/lab/eleven/")
    def eleven_page():
        return page("eleven")

    @bp.route("/lab/flip/")
    def flip_page():
        return page("flip")

    @bp.route("/lab/keys/")
    def keys_page():
        return page("keys")

    # מאגר מפתחות גוגל החינמיים (scripts/lab/gemini_keys.py): הוספה לסוף הרשימה, בלי לדרוס; רק מהמחשב הזה
    @bp.route("/lab/api/keys")
    def keys_status():
        import gemini_keys
        return safe(lambda: {"keys": gemini_keys.status()})

    @bp.route("/lab/api/keys/add", methods=["POST"])
    def keys_add():
        import gemini_keys
        return safe(gemini_keys.add_key, request.get_json(silent=True) or {})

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

    @bp.route("/lab/api/nav")
    def api_nav():
        return safe(hub.nav)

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
            d = hub.item_meta(s, i)                # מהזיכרון — לא משנים אותו, רק עותק בלי נתיבי הקבצים
            return {**d, "listen": [{k: v for k, v in f.items() if k != "path"} for f in d["listen"]]}
        return safe(meta, set_id, item_id)

    @bp.route("/lab/api/board/<set_id>/<item_id>")
    def api_board(set_id, item_id):
        return safe(hub.board, set_id, item_id)

    @bp.route("/lab/api/history")
    def api_history():
        return safe(hub.history)

    @bp.route("/lab/api/scores")
    def api_scores():
        import scoreboard
        return safe(scoreboard.scoreboard)

    # בדיקת אילבן-לאבס (scripts/lab/elevenlabs_test.py). רק מהמחשב הזה (השומר שלמעלה); המפתח לא חוזר לעולם.
    @bp.route("/lab/api/eleven/status")
    def eleven_status():
        import elevenlabs_test
        return safe(elevenlabs_test.status)

    @bp.route("/lab/api/eleven/job")
    def eleven_job():
        import elevenlabs_test
        return safe(elevenlabs_test.job)

    @bp.route("/lab/api/eleven/key", methods=["POST"])
    def eleven_key():
        import elevenlabs_test
        return safe(elevenlabs_test.save_key, request.get_json(silent=True) or {})

    # ניסוי היפוך התפקידים עם גמיני כמתקן (scripts/lab/gemini_flip_test.py). המפתח רק בזיכרון, לזמן ההרצה.
    @bp.route("/lab/api/flip/status")
    def flip_status():
        import gemini_flip_test
        return safe(gemini_flip_test.status)

    @bp.route("/lab/api/flip/job")
    def flip_job():
        import gemini_flip_test
        return safe(gemini_flip_test.job)

    @bp.route("/lab/api/flip/key", methods=["POST"])
    def flip_key():
        import gemini_flip_test
        return safe(gemini_flip_test.save_key, request.get_json(silent=True) or {})

    @bp.route("/lab/api/flip/start", methods=["POST"])
    def flip_start():
        import gemini_flip_test
        return safe(gemini_flip_test.start, request.get_json(silent=True) or {})

    @bp.route("/lab/api/eleven/run", methods=["POST"])
    def eleven_run():
        import elevenlabs_test
        return safe(elevenlabs_test.start, request.get_json(silent=True) or {})

    # ------------------------------------------------------------ נתונים: השוואה חיצונית ותיקוני סרגל
    @bp.route("/lab/api/ext/item")
    def ext_item():
        return safe(ext_api.item_payload_cached, request.args.get("set", ""), request.args.get("item", ""))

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

    # ------------------------------------------------------------ תור הבדיקה והבדיקה בטלפון (09.12.2026)
    def quiz_page(depth: int):
        resp = Response(render_quiz(depth), mimetype="text/html")
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        return resp

    @bp.route("/lab/quiz/")
    def quiz_home():
        return quiz_page(1)

    @bp.route("/lab/quiz/<set_id>/<item_id>/")
    def quiz_item(set_id, item_id):
        try:
            import external_compare as ec
            ec.resolve_item(set_id, item_id)
        except KeyError:
            return err(404, "אין הקלטה כזאת במבחן")
        return quiz_page(3)

    @bp.route("/lab/api/text/<set_id>/<item_id>")
    def api_full_text(set_id, item_id):
        """כל הטקסט הנכון של ההקלטה, עם סימון של מה שתוקן (לתצוגת "התמלול המלא")."""
        return safe(check_queue.full_text, set_id, item_id)

    @bp.route("/lab/api/queue/<set_id>/<item_id>")
    def api_queue(set_id, item_id):
        try:
            limit = max(0, min(5000, int(request.args.get("limit") or 0)))
        except ValueError:
            limit = 0
        tier = request.args.get("tier", "")
        return safe(check_queue.queue, set_id, item_id, limit, tier if tier in ("a", "b", "c") else "")

    @bp.route("/lab/api/quiz/overview")
    def api_quiz_overview():
        return safe(check_queue.overview)

    @bp.route("/lab/api/quiz/where")
    def api_quiz_where():
        """הכתובת של הבדיקה בטלפון ברשת הפרטית (אם המחשב מחובר אליה ומגיש בה את האתר)."""
        return jsonify({"phone": hub.phone_url(), "local": "/lab/quiz/"})

    @bp.route("/lab/api/quiz/sync/<set_id>/<item_id>")
    def api_quiz_sync(set_id, item_id):
        return safe(lambda s, i: {"sync": check_queue.sync_stamp(s, i), "via": g.lab_via}, set_id, item_id)

    @bp.route("/lab/api/quiz/<action>", methods=["POST"])
    def api_quiz_post(action):
        if (request.content_length or 0) <= 0 or request.content_length > 64 * 1024:
            return err(413, "הבקשה גדולה מדי")
        body = request.get_json(silent=True)
        fn = {"decide": check_queue.decide, "undo": check_queue.undo}.get(action)
        if fn is None:
            return err(404, "לא נמצא")
        try:
            return jsonify({**fn(body, g.lab_via), "via": g.lab_via})
        except check_queue.Conflict as e:
            return jsonify({"error": str(e), "conflict": True, "current": e.current}), 409
        except KeyError as e:
            return err(404, str(e).strip("'") or "לא נמצא")
        except ValueError as e:
            return err(400, str(e))
        except Exception as e:  # noqa: BLE001 — תקלה מוחזרת לדף, לא מפילה את השרת
            return err(500, f"תקלה: {e}")

    return bp


def register_lab_routes(app, allowed, private_allowed=None, warm=None) -> None:
    """נרשם בשרת הראשי בדיוק כמו דפי השמיעה: allowed(request) — רק מהמחשב הזה.
    private_allowed(request) — מהרשת הפרטית, ורק לבדיקה בטלפון (ברירת מחדל: private_network_ok).
    warm — לחמם ברקע את החישובים הכבדים (ברירת מחדל: כן, חוץ מבזמן הבדיקות האוטומטיות)."""
    app.register_blueprint(create_blueprint(allowed, private_allowed))
    if warm is None:
        warm = "pytest" not in sys.modules
    if warm:
        warm_up()
