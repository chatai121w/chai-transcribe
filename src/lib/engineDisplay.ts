/**
 * שם המנוע שיצר תמלול — לתצוגה ולקיבוץ.
 *
 * שם המנוע נשמר כטקסט חופשי, ונכתב מהרבה מקומות שונים: פעם כמזהה קצר
 * ("groq"), פעם כשם מלא ("Groq Whisper"), פעם עם מודל בסוגריים ופעם כהקלטה
 * חיה. בלי איחוד, אותו מנוע מופיע ברשימה כמה פעמים. הערך השמור עצמו לא
 * משתנה כאן — זה חישוב לתצוגה בלבד.
 */
import { safeTranscriptString } from './transcriptDisplay';
import { allTranscriptionModels, GEMINI_3_FLASH_ENGINE } from './transcriptionModels';

/** הגרסה צריכה רק את שני השדות האלה, ולכן אין תלות ברכיב שמגדיר אותה. */
interface VersionEngineFields {
  engineLabel?: string | null;
  customPrompt?: string | null;
}

export function legacyEngineLabel(version: VersionEngineFields): string | null {
  if (version.engineLabel?.trim()) return version.engineLabel.trim();
  const prompt = version.customPrompt?.trim() || "";
  const knownEngine = prompt.match(/(?:^|•\s*)((?:Local CUDA|Gemini|Groq(?: Whisper)?|OpenAI(?: Whisper)?|AssemblyAI|Deepgram|Google Speech-to-Text|Whisper)[^•]*)/i);
  return knownEngine?.[1]?.trim() || null;
}

export function splitEngineLabel(value: string | null): { engine: string; model: string | null; detail: string | null } {
  if (!value) return { engine: "המנוע לא נשמר", model: null, detail: null };
  const normalizedEngines: Record<string, string> = {
    openai: "OpenAI Whisper",
    groq: "Groq Whisper",
    google: "Google Speech-to-Text",
    assemblyai: "AssemblyAI",
    deepgram: "Deepgram",
    gemini: "Gemini",
    "local-server": "Local CUDA",
    local: "Whisper בדפדפן",
  };
  const normalizedValue = normalizedEngines[value.toLocaleLowerCase()] || value;
  const match = normalizedValue.match(/^([^()]+?)\s*\((.+)\)$/);
  if (!match) return { engine: normalizedValue, model: null, detail: null };
  const inner = match[2].trim();
  const [model, ...details] = inner.split(",").map((part) => part.trim()).filter(Boolean);
  return { engine: match[1].trim(), model: model || null, detail: details.join(" · ") || null };
}

// השמות ברשימה הקבועה של המודלים באנגלית, ובדיקות קיימות מחכות להם שם —
// לכן השמות העבריים הקצרים לקיבוץ נשמרים כאן בנפרד ולא מחליפים אותם.
export const MODEL_HEBREW_NAMES: Readonly<Record<string, string>> = {
  "ivrit-ai/whisper-large-v3-turbo-ct2": "עברית, מהיר",
  "ivrit-ai/whisper-large-v3-ct2": "עברית, מדויק",
  "portal-daf-yomi/whisper-large-v3-ct2": "גמרא, פורטל הדף היומי",
  "ivrit-ai/yi-whisper-large-v3-turbo-ct2": "יידיש, מהיר",
  "ivrit-ai/yi-whisper-large-v3-ct2": "יידיש, מדויק",
  "large-v3-turbo": "כל השפות, מהיר",
  "large-v3": "כל השפות, מדויק",
};

// המזהה נכתב בכמה מקומות ביד, ולפעמים באותיות גדולות; החיפוש בטבלה לא תלוי בזה
const MODEL_HEBREW_NAMES_LOWER = new Map(
  Object.entries(MODEL_HEBREW_NAMES).map(([model, name]) => [model.toLocaleLowerCase(), name]),
);

const TRAINED_PREFIX = "lora:";
// זה השם שרשימת המנועים נותנת כשהשרת לא שלח שם, ולכן הוא לא מבדיל בין מנועים
const GENERIC_TRAINED_NAME = "מנוע שאומן";

/**
 * שם למנוע מאומן שהשם שלו לא הגיע מהשרת (השרת כבוי, או שהשם ריק).
 * שם אחד לכולם היה מאחד מנועים שונים לכותרת אחת, ולכן מוציאים שם מהמזהה:
 * אימוני הלילה נקראים לפי התאריך והשעה שבהם רצו.
 */
function trainedFallbackName(id: string): string {
  const night = id.match(/^night-(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})$/i);
  if (night) {
    const [, year, month, day, hour, minute] = night;
    const validDate = Number(month) >= 1 && Number(month) <= 12 && Number(day) >= 1 && Number(day) <= 31;
    const validTime = Number(hour) <= 23 && Number(minute) <= 59;
    if (validDate && validTime) {
      return `${GENERIC_TRAINED_NAME} ב-${Number(day)}.${Number(month)}.${year}, ${hour}:${minute}`;
    }
  }
  return `${GENERIC_TRAINED_NAME} (${id})`;
}

function trainedModelName(model: string): string {
  const lower = model.toLocaleLowerCase();
  // השם העברי של מנוע מאומן מגיע מהשרת, ונשמר ברשימת המנועים אחרי שנטען
  const known = allTranscriptionModels().find((entry) => entry.value.toLocaleLowerCase() === lower);
  const knownName = known?.label.trim();
  if (knownName && knownName !== GENERIC_TRAINED_NAME) return knownName;
  return trainedFallbackName(model.slice(TRAINED_PREFIX.length));
}

// "server" ו-"default" נכתבים כשהשרת לא דיווח איזה מודל רץ, ולכן אין להם מודל ידוע
const UNKNOWN_LOCAL_MODELS = new Set(["server", "default"]);

const LOCAL_SERVER_LABEL = "השרת המקומי";

function localServerIdentity(model: string | null): { key: string; label: string } {
  const lower = model?.toLocaleLowerCase() ?? "";
  if (!lower || UNKNOWN_LOCAL_MODELS.has(lower)) return { key: "local-server", label: LOCAL_SERVER_LABEL };
  // המפתח באותיות קטנות, כדי שאותו מודל בכתיב אחר לא ייפצל לשתי קבוצות
  if (lower.startsWith(TRAINED_PREFIX)) {
    return { key: `local-server:${lower}`, label: `${LOCAL_SERVER_LABEL} · ${trainedModelName(model as string)}` };
  }
  const hebrewName = MODEL_HEBREW_NAMES_LOWER.get(lower);
  if (hebrewName) return { key: `local-server:${lower}`, label: `${LOCAL_SERVER_LABEL} · ${hebrewName}` };
  // מודל שאינו מוכר היה מקבל כותרת באנגלית, ושני מודלים עם אותו סוף שם היו מקבלים
  // כותרת זהה בשתי קבוצות; לכן כולם מתאחדים לקבוצה אחת
  return { key: OTHER_LOCAL_MODEL_KEY, label: `${LOCAL_SERVER_LABEL} · מודל אחר` };
}

export const UNKNOWN_ENGINE_KEY = "unknown";
const UNKNOWN_ENGINE = { key: UNKNOWN_ENGINE_KEY, label: "המנוע לא נשמר" };
const OTHER_ENGINE_KEY = "other";
const OTHER_LOCAL_MODEL_KEY = "local-server:other";

const FIXED_LABELS: Record<string, { key: string; label: string }> = {
  manual: { key: "manual", label: "נוצר בעורך" },
  "audio-cut": { key: "audio-cut", label: "קטע שמע חתוך" },
  "audio-cut-local": { key: "audio-cut", label: "קטע שמע חתוך" },
  "drive-import": { key: "drive-import", label: "יובא מהכונן בענן" },
  "translation-source": { key: "translation-source", label: "מקור לתרגום" },
};

const PROVIDERS: Array<{ pattern: RegExp; key: string; label: string }> = [
  // גמיני 3 המהיר (מסלול חינמי, 08.12.2026) נבדל משאר גרסאות גמיני: הוא נמדד בנפרד (90.7% בשיעור
  // ההלכה) ומשווים אותו לבד. חייב להופיע לפני הדפוס הכללי של גמיני.
  { pattern: /^gemini\s*\(\s*(?:google\/)?gemini-3-flash\b/, key: "gemini-3-flash", label: GEMINI_3_FLASH_ENGINE.label },
  { pattern: /^groq\b/, key: "groq", label: "גרוק" },
  { pattern: /^openai\b/, key: "openai", label: "אופן איי איי" },
  { pattern: /^google\b/, key: "google", label: "גוגל" },
  { pattern: /^assemblyai\b/, key: "assemblyai", label: "אסמבלי" },
  { pattern: /^deepgram\b/, key: "deepgram", label: "דיפגרם" },
  { pattern: /^gemini\b/, key: "gemini", label: "ג׳מיני" },
];

/**
 * מפתח קיבוץ יציב ושם עברי לתצוגה.
 *
 * המפתח תלוי רק במזהים ולא בשם, כי השם של מנוע מאומן משתנה לפי זה אם
 * השרת המקומי מחובר.
 */
export function engineIdentity(raw: unknown): { key: string; label: string } {
  let value = safeTranscriptString(raw).trim();
  if (!value) return { ...UNKNOWN_ENGINE };

  // רשומת טקסט אמת היא בחירה של אדם בין כמה מנועים, ולא תוצר של מנוע אחד
  if (/^gold\s*·/i.test(value)) return { key: "gold", label: "טקסט אמת מאומת" };

  // הקלטה חיה מקובצת עם המנוע שתמלל אותה, כדי לא לפצל את אותו מנוע לשתי קבוצות
  const live = value.match(/^live\s*\((.*)\)$/i);
  if (live) {
    value = live[1].trim();
    if (!value) return { ...UNKNOWN_ENGINE };
  }

  const lower = value.toLocaleLowerCase();
  const fixed = FIXED_LABELS[lower];
  if (fixed) return { ...fixed };
  if (lower.startsWith("translation")) return { key: "translation", label: "תרגום" };

  if (lower === "local-server" || lower.startsWith("local cuda") || lower === "cuda whisper") {
    return localServerIdentity(splitEngineLabel(value).model);
  }

  if (lower === "local" || lower === "local (browser)" || lower.startsWith("local browser") || lower === "whisper בדפדפן") {
    return { key: "browser-whisper", label: "תמלול בדפדפן" };
  }
  if (lower === "web speech api") return { key: "browser-speech", label: "זיהוי הדיבור של הדפדפן" };

  const provider = PROVIDERS.find((entry) => entry.pattern.test(lower));
  if (provider) return { key: provider.key, label: provider.label };

  // מנוע שלא זוהה: שם באנגלית לא מתאים לכותרת, וכמה שמות לא מוכרים יכלו לקבל
  // כותרת דומה בכמה קבוצות; לכן כולם בקבוצה אחת
  return { key: OTHER_ENGINE_KEY, label: "מנוע אחר" };
}

/**
 * השם העברי של המנוע לצורך חיפוש, רק כשהשם מתאר מנוע שזוהה באמת.
 * כיתובים שהחלון ממציא ("המנוע לא נשמר", "מנוע אחר", "מודל אחר") אינם נכנסים לחיפוש:
 * בלי זה, חיפוש של מילה כמו "נשמר" או "אחר" היה מוצא הקלטות שהמילה כלל אינה בנתונים שלהן.
 * השם הגולמי של המנוע נכנס לחיפוש בנפרד, ולכן שום יכולת חיפוש אינה אובדת.
 */
export function engineSearchLabel(raw: unknown): string | null {
  const identity = engineIdentity(raw);
  const invented = identity.key === UNKNOWN_ENGINE_KEY
    || identity.key === OTHER_ENGINE_KEY
    || identity.key === OTHER_LOCAL_MODEL_KEY;
  return invented ? null : identity.label;
}
