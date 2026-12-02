/**
 * הופך הודעת שגיאה טכנית באנגלית להסבר בעברית, לפני שהיא מוצגת למשתמש.
 *
 * ב-125 מקומות באתר הוצג תוכן השגיאה כמו שהוא ("Failed to fetch", "Unknown error"). במקום לערוך
 * כל אחד מהם, כל הודעת כישלון עוברת כאן. הודעה שכבר בעברית אינה משתנה.
 */

const KNOWN: ReadonlyArray<readonly [RegExp, string]> = [
  [/failed to fetch dynamically imported module|importing a module script failed/i, 'האתר התעדכן. רענן את הדף ונסה שוב.'],
  [/failed to fetch|networkerror|network request failed|load failed|err_internet|err_network/i, 'אין תשובה. בדוק את החיבור לאינטרנט ואת שרת התמלול.'],
  [/econnrefused|connection refused|server not responding|server unavailable|unhealthy/i, 'השרת אינו פועל או אינו עונה.'],
  [/timed? ?out|timeout|deadline/i, 'הפעולה ארכה יותר מדי זמן ונעצרה.'],
  [/abort|cancell?ed/i, 'הפעולה בוטלה.'],
  [/quota ?exceeded|storage.*(full|quota)|no space/i, 'אין מספיק מקום פנוי לשמירה.'],
  [/invalid login credentials/i, 'כתובת הדואר או הסיסמה אינם נכונים.'],
  [/email not confirmed/i, 'כתובת הדואר עדיין לא אושרה.'],
  [/user already registered/i, 'כתובת הדואר הזאת כבר רשומה.'],
  [/jwt|refresh token|not auth|unauthori[sz]ed|\b401\b/i, 'ההתחברות פגה. התחבר מחדש ונסה שוב.'],
  [/row-level security|permission denied|forbidden|not allowed|\b403\b/i, 'אין הרשאה לפעולה הזאת.'],
  [/rate limit|too many requests|\b429\b/i, 'נשלחו יותר מדי בקשות. המתן מעט ונסה שוב.'],
  [/payment required|insufficient (credit|balance|quota)|\b402\b/i, 'נגמרה היתרה בשירות הזה.'],
  [/api key/i, 'מפתח השירות חסר או אינו תקין.'],
  [/payload too large|too large|\b413\b/i, 'הקובץ גדול מדי.'],
  [/duplicate key|already exists/i, 'הפריט הזה כבר קיים.'],
  [/violates|constraint/i, 'הנתונים לא התקבלו בענן.'],
  [/no response body|no response|stream ended|unexpected (response|end)|no transcription received/i, 'לא התקבלה תשובה מלאה. נסה שוב.'],
  [/not found|does not exist|\b404\b/i, 'הפריט לא נמצא.'],
  [/out of memory|memory access out of bounds|allocation failed/i, 'אין מספיק זיכרון פנוי במחשב לפעולה הזאת.'],
  [/could not decode|unable to decode|decodeaudiodata|no supported source|format error/i, 'לא ניתן לקרוא את קובץ השמע.'],
  [/ffmpeg/i, 'עיבוד קובץ השמע נכשל.'],
  [/unexpected token|json/i, 'התקבלו נתונים בצורה לא תקינה.'],
  [/notallowederror|permission dismissed/i, 'הדפדפן לא קיבל הרשאה.'],
  [/\b5\d\d\b|internal server error|bad gateway/i, 'השרת נתקל בתקלה. נסה שוב בעוד רגע.'],
];

const HEBREW = /[֐-׿]/;
/** רצף באנגלית בתוך הודעה: לפחות שתי מילים, או שם שגיאה של המערכת. */
const ENGLISH_RUN = /[A-Za-z][\x20-\x7e]*[ ][\x20-\x7e]*[A-Za-z0-9)\].]/g;
const GENERIC = 'אירעה תקלה. נסה שוב.';

function translate(text: string): string | null {
  return KNOWN.find(([pattern]) => pattern.test(text))?.[1] ?? null;
}

/** שם קובץ, כתובת או מזהה בודד אינם הודעת שגיאה, ואסור להחליף אותם. */
function isNameOrAddress(text: string): boolean {
  return /\.[A-Za-z0-9]{2,5}$/.test(text) && !/\berror\b|failed/i.test(text) || /^https?:\/\//i.test(text);
}

export function hebrewErrorText(message: string): string {
  const text = message.trim();
  if (!text || !/[A-Za-z]/.test(text)) return message;
  if (HEBREW.test(text)) {
    // הודעה מעורבת: רק החלק האנגלי המוכר מוחלף, כל השאר (שמות, מספרים) נשאר
    return message.replace(ENGLISH_RUN, (run) => translate(run) ?? run);
  }
  if (isNameOrAddress(text)) return message;
  return translate(text) ?? GENERIC;
}
