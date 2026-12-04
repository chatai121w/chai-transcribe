"""
הטלפון כמיקרופון לעוזר החי (04.12.2026).

בעל האתר מכתיב בטלפון עם המקלדת של גוגל — המנוע שהוא מכיר ושמבין אותו היטב — לתוך דף קטן
שהשרת מגיש ברשת הביתית. כל מה שמופיע בתיבה עובר מיד לחלון העוזר במחשב, ו"שלח" שולח לקלוד.
הדף לא צריך מיקרופון: המקלדת של הטלפון היא שמקליטה ומתמללת.

אבטחה: השרת פתוח לרשת (0.0.0.0) ורץ במחשב גם חיבור רשת פרטית (Tailscale). לכן כל נתיב כאן
דורש קוד סודי (נוצר אקראית, נשמר רק במחשב, מוצג רק בחלון העוזר שבמחשב כקוד מהיר), ומקבל
רק כתובות של רשת פרטית — לא בקשות שעברו דרך מנהרה לאינטרנט.
"""
from __future__ import annotations

import hmac
import io
import ipaddress
import os
import secrets
import socket
import time

PORT = 3000
DRAFT_FRESH_SECONDS = 15
KNOWN_SOURCES = ("phone", "shemesh")   # מאיפה הגיעה הודעה: דף הטלפון, או העוזר הקולי "שמש"
# כותרות של מנהרות ושרתי ביניים זרים. X-Forwarded-For לבד מותרת — רק מהעברה של שרת האתר במחשב הזה.
TUNNEL_HEADERS = ("Forwarded", "X-Real-IP", "CF-Connecting-IP", "X-Forwarded-Host", "Cf-Ray", "Ngrok-Trace-Id")
# Tailscale ורשתות פרטיות אחרות בטווח הזה (רשת משותפת של ספקים) — נחשבות פרטיות כאן
SHARED_RANGE = ipaddress.ip_network("100.64.0.0/10")


def token_path(store: str) -> str:
    return os.path.join(store, "phone_token.txt")


def get_token(store: str) -> str:
    path = token_path(store)
    try:
        value = io.open(path, encoding="utf-8").read().strip()
        if len(value) >= 16:
            return value
    except OSError:
        pass
    return new_token(store)


def new_token(store: str) -> str:
    os.makedirs(store, exist_ok=True)
    value = secrets.token_urlsafe(18)
    io.open(token_path(store), "w", encoding="utf-8").write(value)
    return value


def is_private_address(addr: str | None) -> bool:
    try:
        ip = ipaddress.ip_address((addr or "").split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or (ip.version == 4 and ip in SHARED_RANGE)


SITE_MARK = "X-Chai-Remote-Addr"


def client_address(remote_addr: str | None, headers) -> str | None:
    """הכתובת של המכשיר עצמו. חומת האש במחשב חוסמת את שרת התמלול מהרשת, ולכן הטלפון מגיע דרך
    שרת האתר (שער 8080), שמעביר מכאן ומסמן את כתובת הטלפון בכותרת X-Chai-Remote-Addr (שם משלנו:
    שרת ההגשה מוחק כותרות העברה רגילות). סומכים על הסימון רק כשהפנייה באה מהמחשב עצמו."""
    marked = (headers.get(SITE_MARK) or "").strip()
    if marked and is_private_address(remote_addr) and ipaddress.ip_address(_plain(remote_addr)).is_loopback:
        return marked.split(",")[-1].strip()
    return remote_addr


def _host_is_local(headers) -> bool:
    """הפנייה נשלחה לשם של המחשב (localhost) או לכתובת ברשת פרטית — לא לשם ציבורי של מנהרה."""
    host = (headers.get("Host") or "").strip()
    name = host.rsplit(":", 1)[0].strip("[]") if host.count(":") <= 1 or host.startswith("[") else host
    return name == "localhost" or is_private_address(name)


def _plain(addr: str | None) -> str:
    ip = ipaddress.ip_address((addr or "").split("%")[0])
    return str(ip.ipv4_mapped) if ip.version == 6 and ip.ipv4_mapped else str(ip)


def phone_allowed(remote_addr: str | None, headers, token: str, expected: str) -> bool:
    """קוד נכון + המכשיר ברשת פרטית + בלי סימני מנהרה."""
    if not token or not hmac.compare_digest(str(token), expected):
        return False
    if any(headers.get(name) for name in TUNNEL_HEADERS):
        return False
    if headers.get("X-Forwarded-For"):            # שרת האתר לא שולח אותה; מי ששלח — אינו שרת האתר
        return False
    if not _host_is_local(headers):
        return False
    return is_private_address(client_address(remote_addr, headers))


_secure_cache: dict = {"at": 0.0, "value": None}


def secure_base(run=None, clock=time.monotonic) -> str | None:
    """הכתובת המאובטחת של המחשב ברשת הפרטית (טייל-סקייל), אם יש — https://<שם>.ts.net.
    דרכה הטלפון מגיע מכל מקום, והדפדפן מרשה מיקרופון בלחיצה (כתובת מאובטחת). נבדק פעם בדקה."""
    if clock() - _secure_cache["at"] < 60:
        return _secure_cache["value"]
    import json as _json
    import shutil
    import subprocess
    value = None
    exe = shutil.which("tailscale") or "C:/Program Files/Tailscale/tailscale.exe"
    try:
        run = run or (lambda args: subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8))
        status = _json.loads(run([exe, "status", "--json"]).stdout or "{}")
        served = run([exe, "serve", "status", "--json"]).stdout or ""
        names = status.get("CertDomains") or []
        if names and "8080" in served:          # רק כשהכתובת המאובטחת באמת מעבירה לשרת האתר
            value = f"https://{names[0]}"
    except Exception:
        value = None
    _secure_cache.update(at=clock(), value=value)
    return value


def lan_address() -> str:
    """הכתובת של המחשב ברשת הביתית (בלי לשלוח שום דבר החוצה)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def phone_url(store: str, address: str | None = None, port: int = PORT, prefix: str = "") -> str:
    return f"http://{address or lan_address()}:{port}{prefix}/assistant/phone?t={get_token(store)}"


def qr_svg(text: str) -> str:
    import segno
    # צפיפות נמוכה ושוליים לבנים רחבים (4 משבצות, כפי שהתקן דורש): מצלמת טלפון קוראת בקלות גם מהמסך.
    # (04.12.2026: בגודל קטן ובשוליים של 2 הטלפון לא זיהה את הקוד.)
    return segno.make(text, error="l").svg_inline(scale=8, border=4, dark="#000000", light="#ffffff")


class PhoneDraft:
    """מה שמוכתב עכשיו בטלפון — כדי שיופיע בחלון במחשב בזמן אמת."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._text = ""
        self._at = 0.0

    def set(self, text: str) -> None:
        self._text = (text or "")[:4000]
        self._at = self._clock()

    caps: dict = {}
    tablet = None          # הטלפון כלוח ציור (server/assistant_tablet.py)

    def clear(self) -> None:
        self._text, self._at = "", 0.0

    def current(self) -> str:
        return self._text if self._text and self._clock() - self._at < DRAFT_FRESH_SECONDS else ""


# הדף עצמו בקובץ נפרד (שני מסכים: שיחה, ולוח ציור במסך מלא) — נקרא מחדש בכל בקשה, כך ששינוי בו
# לא דורש הפעלה מחדש של השרת.
PHONE_PAGE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assistant_phone_page.html")


_icons: dict = {}


def app_icon(size: int) -> bytes:
    """סמל האפליקציה בטלפון: ריבוע כחול-כהה ובו האות ת. נוצר פעם אחת ונשמר בזיכרון."""
    if size not in _icons:
        from PIL import Image, ImageDraw, ImageFont
        image = Image.new("RGB", (size, size), "#1e3a5f")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("arialbd.ttf", int(size * 0.55))
        except OSError:
            font = ImageFont.load_default()
        draw.text((size / 2, size / 2), "ת", fill="#ffffff", font=font, anchor="mm")
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        _icons[size] = buffer.getvalue()
    return _icons[size]


def app_manifest(token: str) -> dict:
    """תיאור האפליקציה לטלפון ("התקן כאפליקציה"): שם, סמל, ופתיחה במסך מלא ישר לשיחה."""
    return {
        "name": "תמלול — שיחה עם קלוד", "short_name": "תמלול", "lang": "he", "dir": "rtl",
        "start_url": f"../phone?t={token}", "scope": "../", "display": "standalone",
        "background_color": "#f6f4ef", "theme_color": "#1e3a5f",
        "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                  {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                  {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
    }


def phone_page() -> str:
    with io.open(PHONE_PAGE_FILE, encoding="utf-8") as handle:
        return handle.read()


MAX_VOICE_BYTES = 15_000_000      # הודעה קולית: עד כ-15 מגה (כמה דקות)
VOICE_NAME = __import__("re").compile(r"^[0-9]{8}-[0-9]{6}-[a-z0-9]{6}\.(webm|ogg|m4a|mp4|wav)$")


def voice_dir(store: str) -> str:
    return os.path.join(store, "voice")


def register_phone_routes(app, local_allowed, store: str, append, read_log, draft: PhoneDraft | None = None,
                          transcribe=None) -> PhoneDraft:
    """local_allowed: האם הבקשה מהמחשב הזה (לקבלת הקישור). append/read_log: יומן השיחה של העוזר."""
    from flask import Response, jsonify, request

    phone_draft = draft or PhoneDraft()

    def from_phone():
        data = request.get_json(silent=True) or {}
        token = request.args.get("t") or data.get("t") or ""
        if not phone_allowed(request.remote_addr, request.headers, token, get_token(store)):
            return None, (jsonify({"error": "הקישור לא תקף. סרוק שוב את הקוד מחלון העוזר במחשב."}), 403)
        return data, None

    @app.route("/assistant/phone", methods=["GET"])
    def assistant_phone_page():
        _, blocked = from_phone()
        if blocked:
            return Response("<!doctype html><meta charset=utf-8><p dir=rtl style='font:18px sans-serif;padding:20px'>"
                            "הקישור לא תקף. סרוק שוב את הקוד מחלון העוזר במחשב.</p>", status=403, mimetype="text/html")
        response = Response(phone_page(), mimetype="text/html")
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.route("/assistant/phone/manifest.json", methods=["GET"])
    def assistant_phone_manifest():
        _, blocked = from_phone()
        if blocked:
            return blocked
        response = jsonify(app_manifest(get_token(store)))
        response.headers["Content-Type"] = "application/manifest+json"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/assistant/phone/icon-<int:size>.png", methods=["GET"])
    def assistant_phone_icon(size):
        # סמל בלבד, בלי שום מידע — פתוח (הדפדפן מבקש אותו בלי הקוד)
        if size not in (192, 512):
            return jsonify({"error": "גודל לא קיים"}), 404
        return Response(app_icon(size), mimetype="image/png", headers={"Cache-Control": "max-age=86400"})

    @app.route("/assistant/phone/draft", methods=["POST"])
    def assistant_phone_draft():
        data, blocked = from_phone()
        if blocked:
            return blocked
        phone_draft.set(str(data.get("text", "")))
        if isinstance(data.get("caps"), dict):          # מה הדפדפן בטלפון מסוגל (מאובטח? זיהוי דיבור?) — לאבחון
            phone_draft.caps = {k: str(v)[:160] for k, v in list(data["caps"].items())[:5]}
        return jsonify({"ok": True})

    @app.route("/assistant/phone/send", methods=["POST"])
    def assistant_phone_send():
        data, blocked = from_phone()
        if blocked:
            return blocked
        try:
            # מקור ההודעה: דף הטלפון, או העוזר הקולי "שמש" (docs/live-assistant-connect.md). רק ערכים מוכרים.
            via = data.get("via") if data.get("via") in KNOWN_SOURCES else "phone"
            row = append("user", str(data.get("text", "")), store, via=via)
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        phone_draft.clear()
        return jsonify(row)

    @app.route("/assistant/phone/voice", methods=["POST"])
    def assistant_phone_voice():
        """הודעה קולית מהטלפון: ההקלטה נשמרת, מתומללת במנוע שבמחשב, ונכנסת לשיחה עם הטקסט ועם
        הקישור להקלטה (כך גם אפשר לשמוע אותה שוב). אם התמלול נכשל — ההודעה נכנסת בלי טקסט, וההקלטה שמורה."""
        _, blocked = from_phone()
        if blocked:
            return blocked
        audio = request.get_data(cache=False)
        if not audio:
            return jsonify({"error": "לא התקבלה הקלטה"}), 400
        if len(audio) > MAX_VOICE_BYTES:
            return jsonify({"error": "ההקלטה ארוכה מדי"}), 400
        mime = (request.content_type or "audio/webm").split(";")[0].strip()
        ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/wav": "wav"}.get(mime, "webm")
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}.{ext}"
        os.makedirs(voice_dir(store), exist_ok=True)
        with open(os.path.join(voice_dir(store), name), "wb") as handle:
            handle.write(audio)
        try:
            seconds = max(0, min(3600, int(float(request.args.get("seconds") or 0))))
        except ValueError:
            seconds = 0
        text = ""
        try:
            text = (transcribe(audio, name, mime) if transcribe else "").strip()
        except Exception:
            text = ""
        length = f" ({seconds} שניות)" if seconds else ""
        body = f"🎙️ הודעה קולית{length}: {text}" if text else f"🎙️ הודעה קולית{length} — התמלול לא הצליח, ההקלטה שמורה"
        row = append("user", body, store, via="phone", audio=name)
        return jsonify(row)

    @app.route("/assistant/phone/voice/<name>", methods=["GET"])
    def assistant_phone_voice_file(name):
        _, blocked = from_phone()
        if blocked:
            return blocked
        path = os.path.join(voice_dir(store), name)
        if not VOICE_NAME.match(name) or not os.path.exists(path):
            return jsonify({"error": "אין הקלטה כזו"}), 404
        from flask import send_file
        return send_file(path, max_age=0)

    @app.route("/assistant/phone/messages", methods=["GET"])
    def assistant_phone_messages():
        _, blocked = from_phone()
        if blocked:
            return blocked
        try:
            after = int(request.args.get("after", "0"))
        except ValueError:
            after = 0
        return jsonify({"messages": read_log(store, after)[-30:]})

    @app.route("/assistant/phone/link", methods=["GET", "POST"])
    def assistant_phone_link():
        """לחלון במחשב בלבד: הקישור לטלפון וקוד מהיר. POST — קוד סודי חדש (הישן מפסיק לעבוד)."""
        if not local_allowed(request):
            return jsonify({"error": "רק מהמחשב הזה"}), 403
        if request.method == "POST":
            new_token(store)
        # דרך שרת האתר (prefix=/whisper, שער 8080): חומת האש במחשב חוסמת את שרת התמלול מהרשת
        prefix = request.args.get("prefix", "")
        prefix = prefix if prefix in ("", "/whisper") else ""
        try:
            port = int(request.args.get("port") or PORT)
        except ValueError:
            port = PORT
        url = phone_url(store, port=port if 1 <= port <= 65535 else PORT, prefix=prefix)
        # עדיפות לכתובת המאובטחת ברשת הפרטית: עובדת מכל מקום, ומיקרופון בלחיצה (04.12.2026)
        secure = secure_base() if prefix == "/whisper" else None
        if secure:
            url = f"{secure}/whisper/assistant/phone?t={get_token(store)}"
        try:
            svg = qr_svg(url)
        except Exception:
            svg = ""
        return jsonify({"url": url, "qr": svg})

    # הטלפון כלוח ציור: תמונת המסך מהמחשב, וציור באצבע שחוזר למחשב
    from assistant_tablet import register_tablet_routes  # type: ignore
    phone_draft.tablet = register_tablet_routes(app, local_allowed, from_phone, store)

    @app.route("/assistant/phone/open", methods=["POST"])
    def assistant_phone_open():
        """לחלון במחשב בלבד: פותח את דף ההכתבה ישירות בטלפון המחובר בחיבור הפיתוח (adb), בכתובת
        localhost שהדפדפן מחשיב מאובטחת — כך מותר מיקרופון בלחיצה אחת, בלי מקלדת."""
        if not local_allowed(request):
            return jsonify({"error": "רק מהמחשב הזה"}), 403
        try:
            port = int(request.args.get("port") or 8080)
        except ValueError:
            port = 8080
        try:
            # עם הרשת הפרטית — הכתובת המאובטחת (עובדת גם בלי חיבור הפיתוח); אחרת localhost דרך חיבור הפיתוח
            secure = secure_base()
            url = (f"{secure}/whisper/assistant/phone?t={get_token(store)}" if secure
                   else f"http://localhost:{port}/whisper/assistant/phone?t={get_token(store)}")
            device = open_on_phone(url, port)
        except RuntimeError as error:
            return jsonify({"error": str(error)}), 409
        return jsonify({"ok": True, "device": device})

    return phone_draft


def adb_path() -> str | None:
    import shutil
    found = shutil.which("adb")
    if found:
        return found
    guess = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk", "platform-tools", "adb.exe")
    return guess if os.path.exists(guess) else None


def open_on_phone(url: str, port: int, run=None) -> str:
    """מחבר את localhost:<port> בטלפון לשרת האתר במחשב (adb reverse) ופותח שם את הדף."""
    import subprocess
    run = run or (lambda args: subprocess.run(args, capture_output=True, text=True, timeout=15))
    adb = adb_path()
    if not adb:
        raise RuntimeError("כלי החיבור לטלפון (adb) לא נמצא במחשב.")
    listing = run([adb, "devices"]).stdout or ""
    devices = [line.split()[0] for line in listing.splitlines()[1:] if line.strip().endswith("device")]
    if not devices:
        raise RuntimeError("אין טלפון מחובר. הפעל בטלפון 'ניפוי באגים אלחוטי' וחבר אותו, או סרוק את הקוד.")
    device = devices[0]
    reverse = run([adb, "-s", device, "reverse", f"tcp:{port}", f"tcp:{port}"])
    if reverse.returncode != 0:
        raise RuntimeError("לא הצלחתי לחבר את הטלפון למחשב: " + (reverse.stderr or "")[:200])
    # ישר לכרום (בו זיהוי הדיבור הוא של גוגל); בלי זה הטלפון שאל "פתיחה באמצעות" (נמצא 04.12.2026)
    opened = run([adb, "-s", device, "shell", "am", "start", "-a", "android.intent.action.VIEW",
                  "-p", "com.android.chrome", "-d", url])
    if opened.returncode != 0 or "Error" in (opened.stdout or "") + (opened.stderr or ""):
        run([adb, "-s", device, "shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url])
    return device
