/**
 * זיהוי מסכת ודף מתוך שם קובץ או כותרת.
 *
 * הכללים העבריים הם העתק מדויק של parse_daf בשרת (server/daf_hint.py): אותה רשימת מסכתות,
 * אותם קיצורים (ב"ק, ע"ז...), אותה בדיקה שהשם אינו חלק ממילה אחרת, "דף" אופציונלי, מספר
 * באותיות או בספרות, ודף בין 2 ל-180. בנוסף (רק כאן): שמות מסכתות באותיות לועזיות, כמו
 * "arachin20", כי שמות קבצים רבים נכתבים כך. התוצאה נשלחת לשרת בעברית ("ערכין כ"), כך
 * שהשרת מזהה אותה בכללים שלו.
 */

export interface ParsedDaf {
  /** השם באנגלית כמו בספריא, למשל "Arakhin" */
  tractate: string;
  /** שם המסכת בעברית, למשל "ערכין" */
  hebrew: string;
  daf: number;
  /** "ערכין כ" */
  label: string;
}

/** כמו TALMUD_HEBREW בשרת (server/source_finder.py) */
const TALMUD_HEBREW: Record<string, string> = {
  Berakhot: 'ברכות', Shabbat: 'שבת', Eruvin: 'עירובין', Pesachim: 'פסחים', Yoma: 'יומא',
  Sukkah: 'סוכה', Beitzah: 'ביצה', 'Rosh Hashanah': 'ראש השנה', Taanit: 'תענית', Megillah: 'מגילה',
  'Moed Katan': 'מועד קטן', Chagigah: 'חגיגה', Yevamot: 'יבמות', Ketubot: 'כתובות', Nedarim: 'נדרים',
  Nazir: 'נזיר', Sotah: 'סוטה', Gittin: 'גיטין', Kiddushin: 'קידושין', 'Bava Kamma': 'בבא קמא',
  'Bava Metzia': 'בבא מציעא', 'Bava Batra': 'בבא בתרא', Sanhedrin: 'סנהדרין', Makkot: 'מכות',
  Shevuot: 'שבועות', 'Avodah Zarah': 'עבודה זרה', Horayot: 'הוריות', Zevachim: 'זבחים',
  Menachot: 'מנחות', Chullin: 'חולין', Bekhorot: 'בכורות', Arakhin: 'ערכין', Temurah: 'תמורה',
  Keritot: 'כריתות', Meilah: 'מעילה', Tamid: 'תמיד', Niddah: 'נדה', Shekalim: 'שקלים',
};

/** כמו HEBREW_TO_SEFARIA בשרת: כל שם עברי, ועוד כתיב חסר וקיצורים */
const HEBREW_TO_SEFARIA: Record<string, string> = {
  ...Object.fromEntries(Object.entries(TALMUD_HEBREW).map(([english, hebrew]) => [hebrew, english])),
  'חלין': 'Chullin', 'ב"ק': 'Bava Kamma', 'ב"מ': 'Bava Metzia', 'ב"ב': 'Bava Batra',
  'ע"ז': 'Avodah Zarah', 'ר"ה': 'Rosh Hashanah', 'מו"ק': 'Moed Katan',
};

/** תעתיקים לועזיים נפוצים (תוספת של האתר, לא קיימת בשרת) */
const LATIN_ALIASES: Record<string, string[]> = {
  Berakhot: ['berakhot', 'berachot', 'brachot', 'berachos', 'brachos'],
  Shabbat: ['shabbat', 'shabbos', 'shabat'],
  Eruvin: ['eruvin', 'eiruvin'],
  Pesachim: ['pesachim', 'psachim'],
  Yoma: ['yoma'],
  Sukkah: ['sukkah', 'sukka', 'succah'],
  Beitzah: ['beitzah', 'beitza', 'beitsa', 'beitsah', 'betzah'],
  'Rosh Hashanah': ['rosh hashanah', 'rosh hashana', 'rosh hashono'],
  Taanit: ['taanit', 'taanis', "ta'anit"],
  Megillah: ['megillah', 'megilla', 'megila'],
  'Moed Katan': ['moed katan', 'moed kattan'],
  Chagigah: ['chagigah', 'chagiga', 'hagigah'],
  Yevamot: ['yevamot', 'yevamos', 'yebamot'],
  Ketubot: ['ketubot', 'ketubos', 'kesubos', 'ketuvot'],
  Nedarim: ['nedarim'],
  Nazir: ['nazir'],
  Sotah: ['sotah', 'sota'],
  Gittin: ['gittin', 'gitin'],
  Kiddushin: ['kiddushin', 'kidushin'],
  'Bava Kamma': ['bava kamma', 'bava kama', 'baba kamma', 'baba kama'],
  'Bava Metzia': ['bava metzia', 'bava metziah', 'baba metzia', 'bava metsia'],
  'Bava Batra': ['bava batra', 'baba batra', 'bava basra', 'baba basra'],
  Sanhedrin: ['sanhedrin'],
  Makkot: ['makkot', 'makot', 'makkos', 'makos'],
  Shevuot: ['shevuot', 'shevuos', 'shvuot'],
  'Avodah Zarah': ['avodah zarah', 'avoda zara', 'avodah zara', 'avoda zarah'],
  Horayot: ['horayot', 'horayos', 'horiyot'],
  Zevachim: ['zevachim', 'zvachim'],
  Menachot: ['menachot', 'menachos', 'menahot'],
  Chullin: ['chullin', 'chulin', 'hullin'],
  Bekhorot: ['bekhorot', 'bechorot', 'bechoros', 'bekhoros'],
  Arakhin: ['arakhin', 'arachin', 'erchin', 'arakin'],
  Temurah: ['temurah', 'temura'],
  Keritot: ['keritot', 'kritot', 'kerisos', 'kritos'],
  Meilah: ['meilah', 'meila'],
  Tamid: ['tamid'],
  Niddah: ['niddah', 'nidah', 'nida', 'nidda'],
  Shekalim: ['shekalim', 'shkalim'],
};

const LETTER_VALUES: Record<string, number> = {
  'א': 1, 'ב': 2, 'ג': 3, 'ד': 4, 'ה': 5, 'ו': 6, 'ז': 7, 'ח': 8, 'ט': 9, 'י': 10, 'כ': 20, 'ך': 20,
  'ל': 30, 'מ': 40, 'ם': 40, 'נ': 50, 'ן': 50, 'ס': 60, 'ע': 70, 'פ': 80, 'ף': 80, 'צ': 90, 'ץ': 90,
  'ק': 100, 'ר': 200, 'ש': 300, 'ת': 400,
};

const escapeRegExp = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** "כ'" ← 20, "קו" ← 106, "20" ← 20. כמו hebrew_number בשרת. */
export function hebrewNumberValue(token: string): number {
  const clean = token.replace(/["'״׳]/g, '');
  if (/^\d+$/.test(clean)) return Number(clean);
  let sum = 0;
  for (const letter of clean) sum += LETTER_VALUES[letter] ?? 0;
  return sum;
}

/** 20 ← "כ", 15 ← "טו". כמו hebrew_number בקובץ source_finder בשרת. */
export function hebrewNumeral(value: number): string {
  const letters: Array<[number, string]> = [
    [400, 'ת'], [300, 'ש'], [200, 'ר'], [100, 'ק'], [90, 'צ'], [80, 'פ'], [70, 'ע'], [60, 'ס'],
    [50, 'נ'], [40, 'מ'], [30, 'ל'], [20, 'כ'], [10, 'י'], [9, 'ט'], [8, 'ח'], [7, 'ז'], [6, 'ו'],
    [5, 'ה'], [4, 'ד'], [3, 'ג'], [2, 'ב'], [1, 'א'],
  ];
  let number = value;
  let out = '';
  for (const [amount, letter] of letters) {
    while (number >= amount) {
      if (number === 15 || number === 16) {
        out += 'ט' + (number === 15 ? 'ו' : 'ז');
        number = 0;
        break;
      }
      out += letter;
      number -= amount;
    }
  }
  return out;
}

function build(tractate: string, daf: number): ParsedDaf {
  const hebrew = TALMUD_HEBREW[tractate];
  return { tractate, hebrew, daf, label: `${hebrew} ${hebrewNumeral(daf)}` };
}

const HEBREW_PATTERNS = Object.keys(HEBREW_TO_SEFARIA)
  .sort((a, b) => b.length - a.length)
  .map((hebrew) => ({
    hebrew,
    pattern: new RegExp(`(?<![א-ת])${escapeRegExp(hebrew)}(?![א-ת])\\s*(?:דף\\s*)?([א-ת"'״׳]{1,5}|\\d{1,3})`),
  }));

const LATIN_PATTERNS = Object.entries(LATIN_ALIASES)
  .flatMap(([tractate, aliases]) => aliases.map((alias) => ({ tractate, alias })))
  .sort((a, b) => b.alias.length - a.alias.length)
  .map(({ tractate, alias }) => ({
    tractate,
    pattern: new RegExp(`(?<![a-z])${alias.split(' ').map(escapeRegExp).join('\\s*')}\\s*(?:daf\\s*)?(\\d{1,3})(?!\\d)`, 'i'),
  }));

/** מסכת ודף מתוך טקסט חופשי (שם קובץ, כותרת). null כשלא זוהה. */
export function parseDaf(text: string | null | undefined): ParsedDaf | null {
  const clean = (text || '').replace(/_/g, ' ').replace(/-/g, ' ');
  for (const { hebrew, pattern } of HEBREW_PATTERNS) {
    const found = pattern.exec(clean);
    if (found) {
      const number = hebrewNumberValue(found[1]);
      if (number >= 2 && number <= 180) return build(HEBREW_TO_SEFARIA[hebrew], number);
    }
  }
  const latin = clean.replace(/\./g, ' ');
  for (const { tractate, pattern } of LATIN_PATTERNS) {
    const found = pattern.exec(latin);
    if (found) {
      const number = Number(found[1]);
      if (number >= 2 && number <= 180) return build(tractate, number);
    }
  }
  return null;
}

/**
 * מה לשלוח לשרת המקומי בשדה daf_hint. כשזוהה דף — "ערכין כ" (גם משם לועזי שהשרת לא
 * מזהה לבד). כשלא זוהה — שם הקובץ כמו קודם, כך שהתנהגות השרת לא משתנה.
 */
export function dafHintForUpload(fileName: string, known?: string | null): string {
  if (known && known.trim()) return parseDaf(known)?.label ?? known.trim();
  return parseDaf(fileName)?.label ?? fileName;
}

/** כל שמות המסכתות בעברית, לפי סדר הש"ס */
export const TRACTATE_NAMES_HE: readonly string[] = Object.values(TALMUD_HEBREW);
