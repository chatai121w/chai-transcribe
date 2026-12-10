/**
 * מה שנוסע עם הודעה למחשב מעבר לטקסט (10.12.2026): צילום של המסך עם סימון של נקודה, והקלטה קולית.
 * בקשת המשתמש: "דרך הכפתור של הבועה אני אוכל גם להקליט, וגם כשאני פותח את הבועה באותו עמוד זה אוטומטית מצלם
 * את התמונה ויהיה סימון שאני יכול לסמן מה הנקודה".
 */

/** נקודה שסומנה על הצילום: מיקום יחסי (0 עד 1), ומה נמצא שם בדף. */
export interface ShotMark { x: number; y: number; el: { id: string; text: string } | null }

const clamp01 = (n: number) => Math.min(1, Math.max(0, n));

/** מיקום יחסי של נגיעה בתוך תמונה. */
export function markOf(clientX: number, clientY: number, box: { left: number; top: number; width: number; height: number }): { x: number; y: number } {
  return { x: clamp01(box.width ? (clientX - box.left) / box.width : 0), y: clamp01(box.height ? (clientY - box.top) / box.height : 0) };
}

/** מה נמצא בדף מתחת לנקודה שסומנה (בלי חלונית ההודעות עצמה): שם הרכיב והטקסט שלו. */
export function describeAt(x: number, y: number, skip = ".rv-chat, .rv-sheet-back"): ShotMark["el"] {
  if (typeof document === "undefined" || typeof document.elementsFromPoint !== "function") return null;
  const els = document.elementsFromPoint(x * window.innerWidth, y * window.innerHeight).filter(el => !el.closest(skip));
  const hit = els.find(el => el.getAttribute("data-testid")) ?? els[0];
  if (!hit) return null;
  return { id: hit.getAttribute("data-testid") || hit.tagName.toLowerCase(), text: (hit.textContent || "").replace(/\s+/g, " ").trim().slice(0, 80) };
}

/** הצילום כפי שנשלח: מוקטן, ועם עיגול אדום על הנקודה שסומנה. מחזיר null אם אי אפשר לקרוא את התמונה. */
export async function stampShot(src: string, mark: { x: number; y: number } | null, maxWidth = 540, quality = 0.6): Promise<string | null> {
  try {
    const img = new Image();
    img.src = src;
    await img.decode();
    if (!img.naturalWidth || !img.naturalHeight) return null;
    const k = Math.min(1, maxWidth / img.naturalWidth);
    const c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(img.naturalWidth * k));
    c.height = Math.max(1, Math.round(img.naturalHeight * k));
    const g = c.getContext("2d");
    if (!g) return null;
    g.drawImage(img, 0, 0, c.width, c.height);
    if (mark) {
      const cx = mark.x * c.width, cy = mark.y * c.height, r = Math.max(14, c.width * 0.05);
      g.lineWidth = 5; g.strokeStyle = "#ffffff";
      g.beginPath(); g.arc(cx, cy, r, 0, Math.PI * 2); g.stroke();
      g.lineWidth = 3; g.strokeStyle = "#e11d48";
      g.beginPath(); g.arc(cx, cy, r, 0, Math.PI * 2); g.stroke();
      g.fillStyle = "#e11d48";
      g.beginPath(); g.arc(cx, cy, 3, 0, Math.PI * 2); g.fill();
    }
    return c.toDataURL("image/jpeg", quality);
  } catch { return null; }
}

/** הקלטה קולית שרצה עכשיו. stop מחזיר את ההקלטה; cancel זורק אותה. בשני המקרים המיקרופון משתחרר. */
export interface VoiceRec { stop(): Promise<Blob | null>; cancel(): void }

export function canRecord(): boolean {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";
}

export async function startVoice(): Promise<VoiceRec> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const release = () => stream.getTracks().forEach(t => t.stop());
  try {
    const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"].find(m => MediaRecorder.isTypeSupported(m)) || "";
    const rec = new MediaRecorder(stream, { ...(mime ? { mimeType: mime } : {}), audioBitsPerSecond: 32000 });
    const chunks: Blob[] = [];
    rec.ondataavailable = e => { if (e.data && e.data.size) chunks.push(e.data); };
    rec.start(1000);
    return {
      stop: () => new Promise<Blob | null>(resolve => {
        rec.onstop = () => { release(); resolve(chunks.length ? new Blob(chunks, { type: (rec.mimeType || mime || "audio/webm").split(";")[0] }) : null); };
        try { rec.stop(); } catch { release(); resolve(null); }
      }),
      cancel: () => { rec.onstop = null; try { rec.stop(); } catch { /* כבר נעצר */ } release(); },
    };
  } catch (e) { release(); throw e; }
}

export const clock = (secs: number) => `${Math.floor(secs / 60)}:${String(Math.floor(secs % 60)).padStart(2, "0")}`;
