/**
 * ראשי תיבות בשיעורי תורה: מוצא בתמלול צירופים שנכתבו במלואם ואפשר לקצר ("כל שכן" ← כ״ש),
 * ומחליף רק את מה שהמשתמש בחר.
 *
 * למה (03.12.2026): המנוע כותב מה שנאמר, במלואו. בספרים ובעלונים נהוג לקצר, וקיצור ידני
 * של עשרות הופעות בשיעור ארוך מייגע. הרעיון נלקח מאתר תמלול שיעורי תורה אחר (מילאי).
 *
 * כללים:
 * - הצירוף נתפס רק כמילים שלמות. מותרות לפניו אותיות שימוש (ו, ה, ב, כ, ל, מ, ש), עד שתיים,
 *   והן נשמרות לפני הקיצור: "ואחר כך" ← "ואח״כ".
 * - הגרשיים הם התו העברי ״ (כמו בשאר כללי האתר), ולא מירכאות רגילות.
 * - אין המרה אוטומטית: הרשימה מציעה, המשתמש בוחר.
 */

export interface AbbreviationRule {
  phrase: string;
  abbreviation: string;
  group: 'כללי' | 'גמרא' | 'ספרים והלכה' | 'כינויים וברכות' | 'זמנים ומקומות';
}

const G = '״';

export const ABBREVIATIONS: AbbreviationRule[] = [
  // כללי
  { phrase: 'כל שכן', abbreviation: `כ${G}ש`, group: 'כללי' },
  { phrase: 'אחר כך', abbreviation: `אח${G}כ`, group: 'כללי' },
  { phrase: 'על ידי', abbreviation: `ע${G}י`, group: 'כללי' },
  { phrase: 'כמו שכתוב', abbreviation: `כמ${G}ש`, group: 'כללי' },
  { phrase: 'אף על פי כן', abbreviation: `אעפ${G}כ`, group: 'כללי' },
  { phrase: 'אף על פי', abbreviation: `אע${G}פ`, group: 'כללי' },
  { phrase: 'על פי', abbreviation: `ע${G}פ`, group: 'כללי' },
  { phrase: 'אם כן', abbreviation: `א${G}כ`, group: 'כללי' },
  { phrase: 'כל כך', abbreviation: `כ${G}כ`, group: 'כללי' },
  { phrase: 'כמו כן', abbreviation: `כמו${G}כ`, group: 'כללי' },
  { phrase: 'קל וחומר', abbreviation: `ק${G}ו`, group: 'כללי' },
  { phrase: 'דבר אחר', abbreviation: `ד${G}א`, group: 'כללי' },
  { phrase: 'במה דברים אמורים', abbreviation: `במה${G}ד`, group: 'כללי' },
  { phrase: 'חס ושלום', abbreviation: `ח${G}ו`, group: 'כללי' },
  { phrase: 'חס וחלילה', abbreviation: `ח${G}ו`, group: 'כללי' },
  // גמרא
  { phrase: 'תא שמע', abbreviation: `ת${G}ש`, group: 'גמרא' },
  { phrase: 'קא משמע לן', abbreviation: `קמ${G}ל`, group: 'גמרא' },
  { phrase: 'מאי טעמא', abbreviation: `מ${G}ט`, group: 'גמרא' },
  { phrase: 'שמע מינה', abbreviation: `ש${G}מ`, group: 'גמרא' },
  { phrase: 'אי נמי', abbreviation: `א${G}נ`, group: 'גמרא' },
  { phrase: 'הכי נמי', abbreviation: `ה${G}נ`, group: 'גמרא' },
  { phrase: 'לא קשיא', abbreviation: `ל${G}ק`, group: 'גמרא' },
  { phrase: 'מנא הני מילי', abbreviation: `מנה${G}מ`, group: 'גמרא' },
  { phrase: 'תלמוד לומר', abbreviation: `ת${G}ל`, group: 'גמרא' },
  { phrase: 'תנא קמא', abbreviation: `ת${G}ק`, group: 'גמרא' },
  { phrase: 'בית דין', abbreviation: `ב${G}ד`, group: 'גמרא' },
  { phrase: 'דברי הכל', abbreviation: `דה${G}כ`, group: 'גמרא' },
  { phrase: 'תלמידי חכמים', abbreviation: `ת${G}ח`, group: 'גמרא' },
  { phrase: 'תלמיד חכם', abbreviation: `ת${G}ח`, group: 'גמרא' },
  { phrase: 'עבודה זרה', abbreviation: `ע${G}ז`, group: 'גמרא' },
  { phrase: 'ספר תורה', abbreviation: `ס${G}ת`, group: 'גמרא' },
  { phrase: 'רבינו תם', abbreviation: `ר${G}ת`, group: 'גמרא' },
  { phrase: 'רבי שמעון בר יוחאי', abbreviation: `רשב${G}י`, group: 'גמרא' },
  // ספרים והלכה
  { phrase: 'שולחן ערוך', abbreviation: `שו${G}ע`, group: 'ספרים והלכה' },
  { phrase: 'משנה ברורה', abbreviation: `מ${G}ב`, group: 'ספרים והלכה' },
  { phrase: 'אורח חיים', abbreviation: `או${G}ח`, group: 'ספרים והלכה' },
  { phrase: 'יורה דעה', abbreviation: `יו${G}ד`, group: 'ספרים והלכה' },
  { phrase: 'אבן העזר', abbreviation: `אבה${G}ע`, group: 'ספרים והלכה' },
  { phrase: 'חושן משפט', abbreviation: `חו${G}מ`, group: 'ספרים והלכה' },
  { phrase: 'שאלות ותשובות', abbreviation: `שו${G}ת`, group: 'ספרים והלכה' },
  { phrase: 'תורה שבעל פה', abbreviation: `תושבע${G}פ`, group: 'ספרים והלכה' },
  { phrase: 'תורה שבכתב', abbreviation: `תושב${G}כ`, group: 'ספרים והלכה' },
  // כינויים וברכות
  { phrase: 'הקדוש ברוך הוא', abbreviation: `הקב${G}ה`, group: 'כינויים וברכות' },
  { phrase: 'ברוך השם', abbreviation: `ב${G}ה`, group: 'כינויים וברכות' },
  { phrase: 'בעזרת השם', abbreviation: `בעזה${G}י`, group: 'כינויים וברכות' },
  { phrase: 'אם ירצה השם', abbreviation: `אי${G}ה`, group: 'כינויים וברכות' },
  { phrase: 'זכר צדיק לברכה', abbreviation: `זצ${G}ל`, group: 'כינויים וברכות' },
  { phrase: 'זכרונו לברכה', abbreviation: `ז${G}ל`, group: 'כינויים וברכות' },
  { phrase: 'עליו השלום', abbreviation: `ע${G}ה`, group: 'כינויים וברכות' },
  { phrase: 'בית המקדש', abbreviation: `ביהמ${G}ק`, group: 'זמנים ומקומות' },
  { phrase: 'בית המדרש', abbreviation: `ביהמ${G}ד`, group: 'זמנים ומקומות' },
  { phrase: 'בית הכנסת', abbreviation: `ביהכ${G}נ`, group: 'זמנים ומקומות' },
  { phrase: 'ראש השנה', abbreviation: `ר${G}ה`, group: 'זמנים ומקומות' },
  { phrase: 'יום טוב', abbreviation: `יו${G}ט`, group: 'זמנים ומקומות' },
  { phrase: 'חול המועד', abbreviation: `חוה${G}מ`, group: 'זמנים ומקומות' },
  { phrase: 'מוצאי שבת', abbreviation: `מוצ${G}ש`, group: 'זמנים ומקומות' },
  { phrase: 'ערב שבת', abbreviation: `ע${G}ש`, group: 'זמנים ומקומות' },
  { phrase: 'שבת קודש', abbreviation: `שב${G}ק`, group: 'זמנים ומקומות' },
];

export interface AbbreviationMatch {
  rule: AbbreviationRule;
  count: number;
  /** עד שלוש דוגמאות: כמה מילים לפני ואחרי, כדי שאפשר יהיה להחליט. */
  samples: string[];
}

const PREFIX = '[ובכלמשה]{0,2}';

function phrasePattern(phrase: string): RegExp {
  const body = phrase.split(/\s+/).map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+');
  // גבול מילה: לפני — תחילת טקסט או תו שאינו אות; אחרי — סוף טקסט או תו שאינו אות.
  return new RegExp(`(^|[^\\p{L}\\p{M}])(${PREFIX})(${body})(?=$|[^\\p{L}\\p{M}])`, 'gu');
}

function sampleAround(text: string, start: number, end: number): string {
  const before = text.slice(0, start).split(/\s+/).slice(-5).join(' ');
  // ההמשך כמו שהוא בטקסט (כולל פסיק צמוד), עד שש מילים
  const after = (text.slice(end).match(/^\S*(?:\s+\S+){0,5}/) || [''])[0];
  return `${before} [${text.slice(start, end)}]${after}`.replace(/\s+/g, ' ').trim();
}

/** תו שאינו מופיע בתמלול: מסמן מקום שכבר נתפס בצירוף ארוך יותר. */
const HIDDEN = '\u0000';
const SLOT_OPEN = '\u0001';
const SLOT_CLOSE = '\u0002';

/** מסתיר הופעות שכבר נתפסו בצירוף ארוך יותר, באותו אורך בדיוק, כדי שהמקומות בטקסט לא יזוזו. */
function hide(text: string, rule: AbbreviationRule): string {
  return text.replace(phrasePattern(rule.phrase), (_m, boundary: string, prefix: string, body: string) =>
    `${boundary}${HIDDEN.repeat(prefix.length + body.length)}`);
}

/** הצירופים שנמצאו בטקסט, לפי סדר הרשימה. צירוף ארוך קודם לקצר שבתוכו ("אף על פי" לפני "על פי"). */
export function findAbbreviations(text: string): AbbreviationMatch[] {
  const found: AbbreviationMatch[] = [];
  let rest = text;
  for (const rule of ABBREVIATIONS) {
    const samples: string[] = [];
    let count = 0;
    for (const match of rest.matchAll(phrasePattern(rule.phrase))) {
      count += 1;
      if (samples.length < 3) {
        const start = (match.index ?? 0) + match[1].length;
        samples.push(sampleAround(text, start, start + match[2].length + match[3].length));
      }
    }
    if (count) {
      found.push({ rule, count, samples });
      rest = hide(rest, rule);
    }
  }
  return found;
}

/**
 * מחליף רק את הצירופים שנבחרו. אותיות השימוש שלפני הצירוף נשמרות לפני הקיצור.
 * צירוף ארוך שלא נבחר מוגן: בחירה ב"על פי" לא תהפוך "אף על פי" ל"אף ע״פ".
 */
export function applyAbbreviations(text: string, phrases: Iterable<string>): { text: string; count: number } {
  const chosen = new Set(phrases);
  const kept: string[] = [];
  let count = 0;
  let out = text;
  for (const rule of ABBREVIATIONS) {
    out = out.replace(phrasePattern(rule.phrase), (_m, boundary: string, prefix: string, body: string) => {
      if (chosen.has(rule.phrase)) {
        count += 1;
        kept.push(`${prefix}${rule.abbreviation}`);
      } else {
        kept.push(`${prefix}${body}`);
      }
      return `${boundary}${SLOT_OPEN}${kept.length - 1}${SLOT_CLOSE}`;
    });
  }
  out = out.replace(new RegExp(`${SLOT_OPEN}(\\d+)${SLOT_CLOSE}`, 'g'), (_m, index: string) => kept[Number(index)]);
  return { text: out, count };
}
