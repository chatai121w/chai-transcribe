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
FORWARD_HEADERS = ("X-Forwarded-For", "Forwarded", "X-Real-IP", "CF-Connecting-IP", "X-Forwarded-Host")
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


def phone_allowed(remote_addr: str | None, headers, token: str, expected: str) -> bool:
    """קוד נכון + כתובת של רשת פרטית + בלי סימני מנהרה."""
    if not token or not hmac.compare_digest(str(token), expected):
        return False
    if not is_private_address(remote_addr):
        return False
    return not any(headers.get(name) for name in FORWARD_HEADERS)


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


def phone_url(store: str, address: str | None = None) -> str:
    return f"http://{address or lan_address()}:{PORT}/assistant/phone?t={get_token(store)}"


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

    def clear(self) -> None:
        self._text, self._at = "", 0.0

    def current(self) -> str:
        return self._text if self._text and self._clock() - self._at < DRAFT_FRESH_SECONDS else ""


PHONE_PAGE = """<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>הכתבה לעוזר החי</title>
<style>
:root{--bg:#f6f4ef;--fg:#1f2937;--muted:#6b7280;--card:#fff;--line:#e5e1d8;--accent:#1e3a5f;--me:#e8eef7}
@media (prefers-color-scheme:dark){:root{--bg:#111418;--fg:#e5e7eb;--muted:#9ca3af;--card:#1a1f26;--line:#2a313b;--accent:#8fb3e8;--me:#1d2a3d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.5 system-ui,-apple-system,"Segoe UI",Arial,sans-serif;
padding:max(12px,env(safe-area-inset-top)) max(14px,env(safe-area-inset-right)) 12px max(14px,env(safe-area-inset-left))}
h1{font-size:19px;margin:0 0 4px}.hint{color:var(--muted);font-size:14px;margin:0 0 10px}
textarea{width:100%;min-height:34vh;font:inherit;font-size:20px;padding:12px;border:1px solid var(--line);border-radius:12px;background:var(--card);color:var(--fg)}
.row{display:flex;gap:8px;margin:10px 0}button{flex:1;font:inherit;font-weight:600;padding:12px;border-radius:12px;border:0;background:var(--accent);color:#fff}
button.ghost{flex:0 0 auto;background:transparent;color:var(--muted);border:1px solid var(--line)}
#status{font-size:13px;color:var(--muted);min-height:18px}#log{display:flex;flex-direction:column;gap:6px;margin-top:8px}
.m{padding:8px 10px;border-radius:10px;background:var(--card);border:1px solid var(--line);white-space:pre-wrap}.m.u{background:var(--me)}
.m.s{background:transparent;border:0;color:var(--muted);font-size:13px;padding:0 4px}
</style></head><body>
<h1>הכתבה לעוזר החי</h1>
<p class="hint">לחץ על המיקרופון במקלדת של גוגל ודבר. מה שמופיע כאן מופיע מיד גם במחשב.</p>
<textarea id="t" placeholder="דבר או כתוב כאן…" autofocus></textarea>
<div class="row"><button id="send">שלח לקלוד</button><button id="clear" class="ghost">נקה</button></div>
<div id="status"></div>
<div id="log"></div>
<script>
const T=new URLSearchParams(location.search).get('t')||'';const box=document.getElementById('t');const st=document.getElementById('status');
let last=-1,sent='',after=0,timer=0;
async function post(path,body){const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...body,t:T})});
 if(!r.ok)throw new Error((await r.json().catch(()=>({}))).error||'שגיאה');return r.json();}
function syncDraft(){clearTimeout(timer);timer=setTimeout(async()=>{if(box.value===sent)return;sent=box.value;
 try{await post('/assistant/phone/draft',{text:box.value});st.textContent='';}catch(e){st.textContent='אין חיבור למחשב: '+e.message;}},300);}
box.addEventListener('input',syncDraft);
document.getElementById('clear').onclick=()=>{box.value='';syncDraft();box.focus();};
document.getElementById('send').onclick=async()=>{const text=box.value.trim();if(!text)return;
 try{await post('/assistant/phone/send',{text});box.value='';sent='';st.textContent='נשלח ✓';poll();}catch(e){st.textContent='השליחה נכשלה: '+e.message;}};
async function poll(){try{const r=await fetch('/assistant/phone/messages?t='+encodeURIComponent(T)+'&after='+after);if(!r.ok)return;
 const d=await r.json();const log=document.getElementById('log');for(const m of d.messages){after=Math.max(after,m.n);
 if(m.role==='control')continue;const el=document.createElement('div');el.className='m '+(m.role==='user'?'u':m.role==='step'?'s':'');
 el.textContent=(m.role==='step'?'▸ ':'')+m.text;log.prepend(el);}while(log.children.length>12)log.lastChild.remove();}catch(e){}}
poll();setInterval(poll,2500);
</script></body></html>"""


def register_phone_routes(app, local_allowed, store: str, append, read_log, draft: PhoneDraft | None = None) -> PhoneDraft:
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
        response = Response(PHONE_PAGE, mimetype="text/html")
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.route("/assistant/phone/draft", methods=["POST"])
    def assistant_phone_draft():
        data, blocked = from_phone()
        if blocked:
            return blocked
        phone_draft.set(str(data.get("text", "")))
        return jsonify({"ok": True})

    @app.route("/assistant/phone/send", methods=["POST"])
    def assistant_phone_send():
        data, blocked = from_phone()
        if blocked:
            return blocked
        try:
            row = append("user", str(data.get("text", "")), store, via="phone")
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        phone_draft.clear()
        return jsonify(row)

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
        url = phone_url(store)
        try:
            svg = qr_svg(url)
        except Exception:
            svg = ""
        return jsonify({"url": url, "qr": svg})

    return phone_draft
