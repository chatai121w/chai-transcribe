/**
 * מאיפה הבדיקה בטלפון לוקחת מקומות, ולאן היא שולחת תשובות (08.12.2026).
 *
 *   ענן (ברירת המחדל): טבלאות review_items / review_answers ומאגר הקבצים הפרטי review-clips, דרך החיבור
 *     הרגיל של האתר — עובד גם כשהמחשב כבוי. ההרשאות בענן: רק הבעלים רואה וכותב.
 *   ניסיון (?mock=1): תור הבדיקה מהשרת שבמחשב (כמו הבדיקה המקומית), רק מהרשת הפרטית — לבדיקת המסך לפני
 *     שהטבלאות בענן קיימות. במצב הזה שום תשובה לא נשמרת.
 */
import type { SupabaseClient } from "@supabase/supabase-js";
import { supabase } from "@/integrations/supabase/client";
import { getServerUrl } from "@/lib/serverConfig";
import { SendError, type SendResult } from "./outbox";
import { OPS_KEY, rulesFromReadings, type Rule } from "./rules";
import { clipGet, clipSet } from "./storage";
import type { AnswerOp, ConflictNote, CtxFix, Reading, ReviewItem, Severity } from "./types";
import type { AnswerRow } from "./history";
import type { RawChunk, TextAudio } from "./fulltext";

export const BUCKET = "review-clips";
const sb = supabase as unknown as SupabaseClient;

const ITEM_FIELDS = "id,set_id,item_id,set_title,item_title,place_key,kind,tier,priority,why,context_before,place," +
  "context_after,readings,old_key,t0,t1,clip_path,clip_t0,clip_t1,status,conflict_note,updated_at";

export class NotReady extends Error {}

function cloudError(error: { message?: string; code?: string } | null, what: string): Error {
  const msg = error?.message || "";
  if (error?.code === "42P01" || error?.code === "PGRST205" || /does not exist|schema cache/i.test(msg)) {
    return new NotReady("בדיקת התמלולים עוד לא הופעלה בענן");
  }
  return new Error(`${what}: ${msg || "תקלה לא ידועה"}`);
}

/** כל המקומות הפתוחים, לפי סדר החשד. */
export async function fetchOpenItems(): Promise<ReviewItem[]> {
  const out: ReviewItem[] = [];
  for (let from = 0; ; from += 1000) {
    const { data, error } = await sb.from("review_items").select(ITEM_FIELDS).eq("status", "open")
      .order("priority", { ascending: true }).range(from, from + 999);
    if (error) throw cloudError(error, "קריאת המקומות");
    out.push(...((data ?? []) as unknown as ReviewItem[]));
    if (!data || data.length < 1000) return out;
  }
}

/** מקומות שכבר נענו או נסגרו (בטלפון או במחשב): רק ההקלטה והזמן — כדי להציג אילו דקות כבר נבדקו. */
export interface DoneMark { set_id: string; item_id: string; t0: number | null }
export async function fetchDoneMarks(): Promise<DoneMark[]> {
  const out: DoneMark[] = [];
  for (let from = 0; ; from += 1000) {
    const { data, error } = await sb.from("review_items").select("set_id,item_id,t0").neq("status", "open")
      .order("id", { ascending: true }).range(from, from + 999);
    if (error) throw cloudError(error, "קריאת המקומות שנבדקו");
    out.push(...((data ?? []) as unknown as DoneMark[]));
    if (!data || data.length < 1000) return out;
  }
}

/** כל התשובות של המשתמש, עם המקום של כל אחת (09.12.2026) — ללשונית "נבדקו": מה נענה, מתי, ומה קרה עם התשובה במחשב. */
export async function fetchMyAnswers(): Promise<AnswerRow[]> {
  const out: AnswerRow[] = [];
  for (let from = 0; ; from += 1000) {
    const { data, error } = await sb.from("review_answers")
      .select(`id,item_id,kind,chosen_text,typed_text,certain,undo_of,answered_at,status,conflict_note,old_key,apply_result,item:review_items(${ITEM_FIELDS})`)
      .order("answered_at", { ascending: true }).range(from, from + 999);
    if (error) throw cloudError(error, "קריאת התשובות");
    out.push(...((data ?? []) as unknown as AnswerRow[]));
    if (!data || data.length < 1000) return out;
  }
}

/** הטקסט המלא של הקלטה (09.12.2026): השורה המיוחדת "@text" שהמחשב מעלה. ריק אם המחשב עוד לא העלה. */
export interface FullText { chunks: RawChunk[]; audio: TextAudio | null }
export async function fetchFullText(setId: string, itemId: string): Promise<FullText> {
  const { data, error } = await sb.from("review_items").select("readings,clip_path,clip_t1").eq("place_key", "@text").eq("set_id", setId).eq("item_id", itemId).limit(1);
  if (error) throw cloudError(error, "קריאת הטקסט המלא");
  type Piece = { key: string; t0?: number | null; u?: RawChunk["u"]; t?: RawChunk["t"]; audio?: { seg?: number; pad?: number } };
  const row = ((data ?? []) as unknown as { readings: Piece[] | null; clip_path: string | null; clip_t1: number | null }[])[0];
  const pieces = row?.readings ?? [], cut = pieces[0]?.audio;
  // השמע המלא (09.12.2026): תיקייה במאגר עם קטעים של חמש דקות — לנגן שנפתח בנגיעה במילה
  const audio = row?.clip_path && row.clip_t1 && cut?.seg ? { path: row.clip_path, seg: cut.seg, pad: cut.pad ?? 0, duration: row.clip_t1 } : null;
  return { chunks: pieces.map(r => ({ key: r.key, t0: r.t0 ?? null, u: r.u ?? [], ...(r.t ? { t: r.t } : {}) })), audio };
}

/** במצב ניסיון: הטקסט המלא ישר מהשרת שבמחשב. */
export async function fetchMockText(target = "zilberman/lesson"): Promise<FullText> {
  const base = getServerUrl().replace(/\/$/, "");
  const [setId, itemId] = target.split("/");
  const r = await fetch(`${base}/lab/api/text/${encodeURIComponent(setId)}/${encodeURIComponent(itemId)}`, { cache: "no-store" });
  if (!r.ok) throw new Error("השרת שבמחשב לא ענה");
  // במצב ניסיון השמע המלא מגיע ישר מהמחשב, כמו בשאלות
  return { chunks: ((await r.json()) as { chunks: RawChunk[] }).chunks || [], audio: { url: `${base}/lab/audio/${encodeURIComponent(setId)}/${encodeURIComponent(itemId)}` } };
}

/** השורה המיוחדת של כל הקלטה (09.12.2026): אליה נשלחים תיקוני מילה וכללי החלפה, והיא נושאת את הכללים שבתוקף. */
export interface OpsRow { id: string; recording: string; rules: Rule[];
  /** הנושאים של השיעור (גמרא, הלכה...), לכללים "לפי נושא". */
  topics?: string[];
  /** שם ההקלטה ושם המבחן — כדי שהקלטה שכל המקומות שלה נענו תמשיך להופיע ברשימה (09.12.2026). */
  title?: string; setTitle?: string }
export async function fetchOps(): Promise<OpsRow[]> {
  const { data, error } = await sb.from("review_items").select("id,set_id,item_id,set_title,item_title,readings").eq("place_key", OPS_KEY);
  if (error) throw cloudError(error, "קריאת כללי ההחלפה");
  type Row = { id: string; set_id: string; item_id: string; set_title: string | null; item_title: string | null; readings: Reading[] | null };
  return ((data ?? []) as unknown as Row[]).map(r => ({ id: r.id, recording: `${r.set_id}/${r.item_id}`, rules: rulesFromReadings(r.readings ?? []),
    title: r.item_title || r.item_id, setTitle: r.set_title || r.set_id,
    topics: [...((r.readings ?? []).find(x => x.key === "@topics")?.names ?? [])] }));
}

/** הערות מהמחשב: תשובות שלא הוחלו כי המקום כבר הוכרע אחרת. */
export async function fetchConflicts(): Promise<ConflictNote[]> {
  const { data, error } = await sb.from("review_answers")
    .select("id,item_id,conflict_note,answered_at,item:review_items(place,item_title)")
    .eq("status", "conflict").order("answered_at", { ascending: false }).limit(20);
  if (error) throw cloudError(error, "קריאת ההערות");
  type Row = { id: string; item_id: string; conflict_note: string | null; answered_at: string;
    item: { place: string; item_title: string | null } | null };
  return ((data ?? []) as unknown as Row[]).map(r => ({
    answer_id: r.id, item_id: r.item_id, place: r.item?.place ?? "", item_title: r.item?.item_title ?? null,
    note: r.conflict_note || "", answered_at: r.answered_at,
  }));
}

/** שליחת תשובה. מזהה שכבר קיים = הצלחה. בלי חיבור / התחברות שפגה = לנסות שוב. */
export async function sendAnswer(op: AnswerOp): Promise<SendResult> {
  const row = {
    id: op.id, item_id: op.item_id, kind: op.kind, chosen_text: op.chosen_text, typed_text: op.typed_text,
    certain: op.certain, names: op.names, old_key: op.old_key, undo_of: op.undo_of, device: op.device,
    answered_at: op.answered_at,
  };
  let res: { error: { message?: string; code?: string } | null; status: number };
  try {
    res = await sb.from("review_answers").insert(row);
  } catch (e) {
    throw new SendError("אין חיבור", true);
  }
  if (!res.error) return "ok";
  const code = res.error.code || "";
  if (code === "23505") return "duplicate";
  // המקום נמחק מהענן, או ערך לא חוקי — אין טעם לנסות שוב
  if (code === "23503" || code === "23514" || code === "22P02") throw new SendError(res.error.message || code, false);
  // כל השאר (רשת, שרת, התחברות שפגה, הרשאות לפני שהמשתמש נכנס) — נשמר בטלפון וננסה שוב
  throw new SendError(res.error.message || "השליחה נכשלה", true);
}

/** קטע השמע של מקום: מהזיכרון בטלפון, ואם אין — מהענן (ונשמר לפעם הבאה). */
export async function clipBlob(path: string, download = true): Promise<Blob | null> {
  const hit = await clipGet(path);
  if (hit) return hit;
  if (!download) return null;
  const { data, error } = await sb.storage.from(BUCKET).download(path);
  if (error || !data) return null;
  await clipSet(path, data);
  return data;
}

/** הורדה מראש של הקטעים של המקומות הבאים בתור (כדי שיעבוד גם בלי חיבור). */
export async function prefetchClips(paths: string[], stop: () => boolean = () => false): Promise<number> {
  let n = 0;
  for (const p of paths) {
    if (stop()) break;
    if (await clipGet(p)) continue;
    if (await clipBlob(p)) n++;
  }
  return n;
}

// ------------------------------------------------------------------ מצב ניסיון: התור מהשרת שבמחשב
export function mockAllowed(): boolean {
  const h = typeof location !== "undefined" ? location.hostname : "";
  return h === "localhost" || h === "127.0.0.1" || h.endsWith(".ts.net");
}

interface LabQueueItem {
  id: string; kind: "ref" | "listen"; tier: "a" | "b" | "c"; why: string; old_key?: string | null;
  t0: number | null; t1: number | null; before: string[]; place: string; after: string[]; readings: Reading[];
  severity?: Severity | null;
  alone?: boolean; sample?: boolean; fixed?: CtxFix[];
  /** כלל של "אחוזים גבוהים" מציע במקום הזה את הטקסט הזה. */
  suggest?: string;
  /** מספר מקום השמיעה שהשאלה היא על מילים שנשארו בו בלי הכרעה. */
  partial?: number | null;
  /** מה המנועים כתבו במקום מילות ההקשר. */
  ctx_alts?: { b?: Record<string, [string, number][]>; a?: Record<string, [string, number][]> };
}

/** במצב ניסיון: ההקלטה עצמה (מפתח ושם), גם כשלא נשאר בה אף מקום לבדיקה. */
export async function fetchMockRecording(target = "zilberman/lesson"): Promise<{ key: string; title: string; setTitle: string }> {
  const base = getServerUrl().replace(/\/$/, "");
  const [setId, itemId] = target.split("/");
  const r = await fetch(`${base}/lab/api/queue/${encodeURIComponent(setId)}/${encodeURIComponent(itemId)}?limit=1`, { cache: "no-store" });
  if (!r.ok) throw new Error("השרת שבמחשב לא ענה");
  const q = await r.json() as { set: string; item: string; title: string; item_title: string };
  return { key: `${q.set}/${q.item}`, title: q.item_title || q.item, setTitle: q.title || q.set };
}

export async function fetchMockItems(target = "zilberman/lesson", limit = 60): Promise<ReviewItem[]> {
  const base = getServerUrl().replace(/\/$/, "");
  const [setId, itemId] = target.split("/");
  const r = await fetch(`${base}/lab/api/queue/${encodeURIComponent(setId)}/${encodeURIComponent(itemId)}?limit=${limit}`, { cache: "no-store" });
  if (!r.ok) throw new Error("השרת שבמחשב לא ענה (מצב ניסיון עובד רק מהרשת הפרטית כשהמחשב דלוק)");
  const q = await r.json() as { set: string; item: string; title: string; item_title: string; items: LabQueueItem[] };
  const audio = `${base}/lab/audio/${encodeURIComponent(q.set)}/${encodeURIComponent(q.item)}`;
  return q.items.map((x, i) => ({
    id: `${q.set}/${q.item}/${x.id}`, set_id: q.set, item_id: q.item, set_title: q.title, item_title: q.item_title,
    place_key: x.id, kind: x.kind, tier: x.tier, priority: i, why: x.why, context_before: x.before || [], place: x.place || "",
    // דרגת המשמעות נוסעת על הנוסח הראשון — כמו שהמחשב מעלה אותה לענן
    context_after: x.after || [], readings: (x.readings || []).map((r, k) => (k !== 0 ? r : {
      ...r, ...(x.severity ? { sev: x.severity } : {}),
      ...(x.alone || x.sample || x.fixed?.length || x.suggest || x.partial != null || x.ctx_alts ? { flags: { ...(x.alone ? { alone: true } : {}), ...(x.sample ? { sample: true } : {}),
        ...(x.ctx_alts && Object.keys(x.ctx_alts).length ? { ctx: x.ctx_alts } : {}),
        ...(x.fixed?.length ? { fixed: x.fixed } : {}), ...(x.suggest ? { rule: x.suggest } : {}), ...(x.partial != null ? { partial: true } : {}) } } : {}),
    })),
    old_key: x.old_key ?? null, t0: x.t0, t1: x.t1,
    clip_path: null, clip_t0: null, clip_t1: null, status: "open", conflict_note: null, audio_url: audio,
  }));
}

/** התכתבות מתוך האפליקציה (10.12.2026): השיחה נוסעת בשורה מיוחדת ("@chat") שהמחשב כותב — ההודעות שלי והתשובות. */
export interface ChatMsg { id: string; from: "user" | "claude"; text: string; at: string; voice?: number; img?: boolean; mark?: boolean }
/** הקלטה קולית שנוסעת עם הודעה למחשב (10.12.2026): נשמרת במאגר הקבצים הפרטי, בתיקייה של המשתמש. מחזיר את הנתיב. */
export async function uploadVoice(id: string, blob: Blob): Promise<string> {
  const uid = (await sb.auth.getSession()).data.session?.user.id;
  if (!uid) throw new Error("לא מחובר");
  const type = (blob.type || "audio/webm").split(";")[0];
  const path = `${uid}/chat/${id}.${type.includes("ogg") ? "ogg" : "webm"}`;
  const up = sb.storage.from(BUCKET).upload(path, blob, { contentType: type, upsert: true });
  const late = new Promise<never>((_, no) => window.setTimeout(() => no(new Error("השליחה לוקחת יותר מדי זמן")), 45_000));
  const { error } = await Promise.race([up, late]);
  if (error) throw new Error(error.message || "שליחת ההקלטה נכשלה");
  return path;
}
export async function fetchChat(): Promise<ChatMsg[]> {
  const { data, error } = await sb.from("review_items").select("readings").eq("place_key", "@chat").limit(1);
  if (error) throw cloudError(error, "קריאת ההודעות");
  type Piece = { text?: string; key?: string; names?: string[]; is_main?: boolean; count?: number; families?: string[] };
  const pieces = ((data ?? []) as unknown as { readings: Piece[] | null }[])[0]?.readings ?? [];
  return pieces.map(p => ({ id: p.key || "", from: p.is_main ? "claude" as const : "user" as const, text: p.text || "", at: p.names?.[1] || "",
    voice: p.count || undefined, img: p.families?.includes("img") || undefined, mark: p.families?.includes("mark") || undefined }));
}
/** מצב ניסיון: השיחה מהמחשב שבבית (בבדיקות — תשובה מלאכותית). בלי שרת — שיחה ריקה. */
export async function fetchMockChat(): Promise<ChatMsg[]> {
  try {
    const r = await fetch(`${getServerUrl().replace(/\/$/, "")}/lab/api/chat`, { cache: "no-store" });
    return r.ok ? (((await r.json()) as { messages?: ChatMsg[] }).messages || []) : [];
  } catch { return []; }
}
