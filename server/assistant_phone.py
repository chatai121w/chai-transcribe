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


PHONE_PAGE = """<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>הכתבה לעוזר החי</title>
<style>
:root{--bg:#f6f4ef;--fg:#1f2937;--muted:#6b7280;--card:#fff;--line:#e5e1d8;--accent:#1e3a5f;--me:#e8eef7}
@media (prefers-color-scheme:dark){:root{--bg:#111418;--fg:#e5e7eb;--muted:#9ca3af;--card:#1a1f26;--line:#2a313b;--accent:#8fb3e8;--me:#1d2a3d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.5 system-ui,-apple-system,"Segoe UI",Arial,sans-serif;
padding:max(12px,env(safe-area-inset-top)) max(14px,env(safe-area-inset-right)) 12px max(14px,env(safe-area-inset-left))}
h1{font-size:19px;margin:0 0 4px}.hint{color:var(--muted);font-size:14px;margin:0 0 6px;text-align:center}
textarea{width:100%;min-height:34vh;font:inherit;font-size:20px;padding:12px;border:1px solid var(--line);border-radius:12px;background:var(--card);color:var(--fg)}
.row{display:flex;gap:8px;margin:10px 0}button{flex:1;font:inherit;font-weight:600;padding:12px;border-radius:12px;border:0;background:var(--accent);color:#fff}
button.ghost{flex:0 0 auto;background:transparent;color:var(--muted);border:1px solid var(--line)}
#status{font-size:13px;color:var(--muted);min-height:18px}.mic{display:block;margin:6px auto 8px;width:92px;height:92px;border-radius:50%;font-size:40px;padding:0;flex:none;background:var(--accent);box-shadow:0 4px 14px rgba(0,0,0,.18)}.mic.on{background:#dc2626;animation:p 1.2s infinite}@keyframes p{50%{box-shadow:0 0 0 14px rgba(220,38,38,.18)}}#interim{color:var(--muted);font-style:italic;min-height:1.4em;margin:0 2px 6px}#board{margin-top:14px;border-top:1px solid var(--line);padding-top:8px}#board h2{font-size:17px;margin:0 0 2px}#stage{position:relative;display:none;margin-top:6px;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:#fff}#stage img{display:block;width:100%;height:auto;user-select:none;-webkit-user-drag:none}#pad{position:absolute;inset:0;width:100%;height:100%;touch-action:none}#padTools{display:none}#log{display:flex;flex-direction:column;gap:6px;margin-top:8px}
.m{padding:8px 10px;border-radius:10px;background:var(--card);border:1px solid var(--line);white-space:pre-wrap}.m.u{background:var(--me)}
.m.s{background:transparent;border:0;color:var(--muted);font-size:13px;padding:0 4px}
</style></head><body>
<h1>הכתבה לעוזר החי</h1>
<button id="mic" class="mic" aria-label="דבר">🎤</button>
<p class="hint" id="hint">לחץ על המיקרופון ודבר. המילים מופיעות כאן ובמחשב תוך כדי.</p>
<div id="interim"></div>
<textarea id="t" placeholder="דבר או כתוב כאן…"></textarea>
<div class="row"><button id="send">שלח לקלוד</button><button id="clear" class="ghost">נקה</button></div>
<div id="status"></div>
<section id="board"><h2>לוח ציור</h2>
<p class="hint">רואים כאן את המסך שבמחשב, ומציירים עליו באצבע. ההערה — מהתיבה שלמעלה (בקול או בכתב).</p>
<div class="row"><button id="shot">צלם את המסך במחשב</button></div>
<div id="stage"><img id="screen" alt="המסך במחשב"><canvas id="pad"></canvas></div>
<div class="row" id="padTools"><button id="sendDraw">שלח ציור לקלוד</button><button id="undoDraw" class="ghost">בטל</button><button id="clearDraw" class="ghost">נקה</button></div>
</section>
<div id="log"></div>
<script>
const T=new URLSearchParams(location.search).get('t')||'';const box=document.getElementById('t');const st=document.getElementById('status');
const B=location.pathname.split('/assistant/phone')[0];
const micBtn=document.getElementById('mic');const hint=document.getElementById('hint');const interimEl=document.getElementById('interim');
let sent='',after=0,timer=0,interim='';
async function post(path,body){const r=await fetch(B+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...body,t:T})});
 if(!r.ok)throw new Error((await r.json().catch(()=>({}))).error||'שגיאה');return r.json();}
// מה שהמחשב רואה: הטקסט שבתיבה ועוד המילים שעוד לא סופיות
function current(){return (box.value+(interim?(box.value&&!box.value.endsWith(' ')?' ':'')+interim:'')).trim();}
function syncDraft(){clearTimeout(timer);timer=setTimeout(async()=>{const v=current();if(v===sent)return;sent=v;
 try{await post('/assistant/phone/draft',{text:v});st.textContent='';}catch(e){st.textContent='אין חיבור למחשב: '+e.message;}},250);}
box.addEventListener('input',syncDraft);
document.getElementById('clear').onclick=()=>{box.value='';interim='';interimEl.textContent='';syncDraft();};
document.getElementById('send').onclick=async()=>{stopMic();const text=current();if(!text)return;
 try{await post('/assistant/phone/send',{text});box.value='';interim='';interimEl.textContent='';sent='';st.textContent='נשלח ✓';poll();}catch(e){st.textContent='השליחה נכשלה: '+e.message;}};
async function poll(){try{const r=await fetch(B+'/assistant/phone/messages?t='+encodeURIComponent(T)+'&after='+after);if(!r.ok)return;
 const d=await r.json();const log=document.getElementById('log');for(const m of d.messages){after=Math.max(after,m.n);
 if(m.role==='control')continue;const el=document.createElement('div');el.className='m '+(m.role==='user'?'u':m.role==='step'?'s':'');
 el.textContent=(m.role==='step'?'▸ ':'')+m.text;log.prepend(el);}while(log.children.length>12)log.lastChild.remove();}catch(e){}}
poll();setInterval(poll,2500);

// מיקרופון בלחיצה: זיהוי הדיבור של הדפדפן (בכרום בטלפון — המנוע של גוגל). הדפדפן מרשה רק בכתובת מאובטחת
// (כמו localhost); בכתובת רגילה ברשת — הכפתור פותח את המקלדת, ושם מדברים במיקרופון שלה.
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;const canMic=!!SR&&window.isSecureContext;
let rec=null,listening=false;
post('/assistant/phone/draft',{text:'',caps:{secure:window.isSecureContext,speech:!!SR,agent:navigator.userAgent.slice(0,120)}}).catch(()=>{});
if(!canMic){hint.textContent=window.isSecureContext?'בדפדפן הזה אין זיהוי דיבור. לחץ על התיבה ודבר במיקרופון של המקלדת.'
 :'כדי לדבר בלחיצה אחת, פתח את הדף מהכפתור "פתח בטלפון" שבמחשב. בינתיים: לחץ על המיקרופון במקלדת.';}
function stopMic(){listening=false;if(rec){try{rec.stop();}catch(e){}}micBtn.classList.remove('on');}
function startMic(){rec=new SR();rec.lang='he-IL';rec.continuous=true;rec.interimResults=true;
 rec.onresult=(ev)=>{interim='';for(let i=ev.resultIndex;i<ev.results.length;i++){const r=ev.results[i];
  if(r.isFinal){const add=r[0].transcript.trim();if(add)box.value=(box.value.trim()?box.value.trim()+' ':'')+add;}else interim+=r[0].transcript;}
  interimEl.textContent=interim;syncDraft();};
 rec.onerror=(ev)=>{if(ev.error==='not-allowed'||ev.error==='service-not-allowed'){listening=false;micBtn.classList.remove('on');
  st.textContent='הדפדפן לא מרשה מיקרופון. אשר גישה למיקרופון, או דבר דרך המקלדת.';}};
 rec.onend=()=>{interim='';interimEl.textContent='';syncDraft();if(listening){try{rec.start();}catch(e){}}};  // כרום עוצר אחרי שתיקה — ממשיכים
 listening=true;micBtn.classList.add('on');st.textContent='מקשיב… לחץ שוב כדי לעצור';try{rec.start();}catch(e){}}
// לוח ציור: מבקשים מהמחשב צילום של מה שפתוח, ומציירים עליו באצבע. הנקודות נשמרות בפיקסלים של המסך
// במחשב (התמונה בקנה מידה 1), כך שהציור מופיע במחשב בדיוק באותו מקום.
const img=document.getElementById('screen'),pad=document.getElementById('pad'),stage=document.getElementById('stage');
const shotBtn=document.getElementById('shot');let strokes=[],cur=null,screenVersion=0;
function fitPad(){pad.width=img.clientWidth;pad.height=img.clientHeight;drawAll();}
function drawAll(){const c=pad.getContext('2d');c.clearRect(0,0,pad.width,pad.height);const k=pad.width/(img.naturalWidth||1);
 c.lineWidth=4;c.lineCap='round';c.lineJoin='round';c.strokeStyle='#7c3aed';
 for(const s of strokes.concat(cur?[cur]:[])){c.beginPath();s.forEach(([x,y],i)=>i?c.lineTo(x*k,y*k):c.moveTo(x*k,y*k));c.stroke();}}
function at(ev){const r=pad.getBoundingClientRect();const k=(img.naturalWidth||1)/r.width;return [Math.round((ev.clientX-r.left)*k),Math.round((ev.clientY-r.top)*k)];}
pad.addEventListener('pointerdown',ev=>{pad.setPointerCapture(ev.pointerId);cur=[at(ev)];drawAll();});
pad.addEventListener('pointermove',ev=>{if(!cur)return;cur.push(at(ev));drawAll();});
const endStroke=()=>{if(cur&&cur.length>1)strokes.push(cur);cur=null;drawAll();};
pad.addEventListener('pointerup',endStroke);pad.addEventListener('pointercancel',endStroke);
img.addEventListener('load',()=>{stage.style.display='block';document.getElementById('padTools').style.display='flex';fitPad();});
window.addEventListener('resize',fitPad);
async function meta(){const r=await fetch(B+'/assistant/phone/screen/meta?t='+encodeURIComponent(T));return r.ok?r.json():{};}
shotBtn.onclick=async()=>{shotBtn.disabled=true;shotBtn.textContent='מצלם במחשב…';
 try{const before=(await meta()).version||0;await post('/assistant/phone/screen/request',{});let m={};
  for(let i=0;i<30;i++){await new Promise(r=>setTimeout(r,600));m=await meta();if((m.version||0)>before)break;}
  if((m.version||0)<=before)throw new Error('המחשב לא צילם — האם האתר פתוח שם?');
  screenVersion=m.version;strokes=[];img.src=B+'/assistant/phone/screen?t='+encodeURIComponent(T)+'&v='+m.version;st.textContent='';}
 catch(e){st.textContent='הצילום נכשל: '+e.message;}finally{shotBtn.disabled=false;shotBtn.textContent='צלם שוב את המסך במחשב';}};
document.getElementById('undoDraw').onclick=()=>{strokes.pop();drawAll();};
document.getElementById('clearDraw').onclick=()=>{strokes=[];drawAll();};
document.getElementById('sendDraw').onclick=async()=>{stopMic();const note=current();
 if(!strokes.length&&!note){st.textContent='צייר משהו על התמונה, או כתוב הערה.';return;}
 try{await post('/assistant/phone/annotate',{strokes:strokes.map(s=>s.filter((_,i)=>i%2===0||i===s.length-1)),note,version:screenVersion});
  strokes=[];drawAll();box.value='';interim='';interimEl.textContent='';syncDraft();st.textContent='הציור נשלח ✓ — מופיע עכשיו על המסך במחשב';poll();}
 catch(e){st.textContent='השליחה נכשלה: '+e.message;}};
micBtn.onclick=()=>{if(!canMic){box.focus();return;}if(listening){stopMic();st.textContent='';}else startMic();};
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
        if isinstance(data.get("caps"), dict):          # מה הדפדפן בטלפון מסוגל (מאובטח? זיהוי דיבור?) — לאבחון
            phone_draft.caps = {k: str(v)[:160] for k, v in list(data["caps"].items())[:5]}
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
        # דרך שרת האתר (prefix=/whisper, שער 8080): חומת האש במחשב חוסמת את שרת התמלול מהרשת
        prefix = request.args.get("prefix", "")
        prefix = prefix if prefix in ("", "/whisper") else ""
        try:
            port = int(request.args.get("port") or PORT)
        except ValueError:
            port = PORT
        url = phone_url(store, port=port if 1 <= port <= 65535 else PORT, prefix=prefix)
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
            device = open_on_phone(f"http://localhost:{port}/whisper/assistant/phone?t={get_token(store)}", port)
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
