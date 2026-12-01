/**
 * השוואה בין הטקסט שנערך בעורך לבין גרסה אחרת של אותו תמלול, לצורך "מצב השוואה"
 * בעורך עם שני הצדדים: לראות את ההבדלים צבועים ולקחת נוסח מהגרסה בלחיצה.
 *
 * היישור עצמו נעשה בחישוב הקיים (textAdjudication), כדי שהעורך ומסך ההשוואה יסכימו
 * על מה נחשב הבדל. כאן נוספים שלושה דברים שהעורך צריך:
 *
 * 1. חלוקה למקטעים. החישוב הקיים בונה טבלה בגודל מספר המילים בצד אחד כפול מספר
 *    המילים בצד השני. בשיעור של עשרת אלפים מילים זו טבלה של מאה מיליון תאים, והיא
 *    נבנית מחדש אחרי כל תיקון. לכן טקסט ארוך מחולק קודם לפי "עוגנים" — רצף של ארבע
 *    מילים שמופיע פעם אחת בדיוק בכל צד — וכל מקטע מיושר לבדו.
 * 2. סיווג ההבדלים. מתקן שמוסיף פסיקים ונקודות יוצר מאות הבדלים שאינם שינוי במילים.
 *    הם מסווגים בנפרד כדי שאפשר יהיה להסתיר אותם.
 * 3. לקיחת נוסח מהגרסה בלי לשבור את העימוד: הרווח או מעבר השורה שאחרי המילה נשארים
 *    כפי שהיו בטקסט הנערך.
 *
 * בכל מקום כאן: "שמאל" של היחידה הוא הטקסט הנערך, ו"ימין" הוא הגרסה האחרת.
 */
import {
  buildAdjudicationUnits,
  comparableWordKey,
  composeCorrectedSideText,
  type AdjudicationUnit,
} from "./textAdjudication";

/** equal: זהה. spacing: רק רווח או מעבר שורה. punctuation: רק פיסוק, ניקוד או גרשיים. words: מילים שונות. */
export type CompareUnitType = "equal" | "spacing" | "punctuation" | "words";

export type CompareUnit = AdjudicationUnit & { type: CompareUnitType };

export type VersionCompare =
  | { tooLarge: false; units: CompareUnit[] }
  | { tooLarge: true; units: [] };

export type VersionCompareOptions = {
  /** אורך מקטע רצוי, במילים. */
  segmentTarget?: number;
  /** עד כמה תאים מיישרים בלי לחלק למקטעים. */
  directCells?: number;
  /** כמה תאים מותר למקטע אחד; מעבר לזה ההשוואה נחשבת גדולה מדי. */
  maxSegmentCells?: number;
};

const DEFAULT_SEGMENT_TARGET = 600;
const DEFAULT_DIRECT_CELLS = 1_500_000;
// 16 מיליון תאים הם כ-32 מגה זמניים וחלקיק שנייה; גם מונה היישור (עד 65,535) אינו גולש
const DEFAULT_MAX_SEGMENT_CELLS = 16_000_000;
const ANCHOR_WORDS = 4;

const TOKEN_RE = /\S+\s*/g;

/** אותה חלוקה כמו ביישור: כל מילה יחד עם הרווח או מעבר השורה שאחריה. */
function tokensOf(text: string): string[] {
  return text.match(TOKEN_RE) || [];
}

function classify(unit: AdjudicationUnit): CompareUnitType {
  if (unit.kind === "equal") return "equal";
  const mine = unit.leftText.trim();
  const theirs = unit.rightText.trim();
  if (mine === theirs) return "spacing";
  // משווים רק את המילים עצמן. סימן שעומד לבדו ("א - ב" מול "א ב") אינו מילה, ולכן הוספה
  // או הסרה שלו היא הבדל של פיסוק — מתקן אוטומטי יוצר מאות כאלה.
  const wordKeys = (side: string) => (side ? side.split(/\s+/) : [])
    .map(comparableWordKey)
    .filter((key) => key.startsWith("word:"));
  const mineKeys = wordKeys(mine);
  const theirKeys = wordKeys(theirs);
  if (mineKeys.length === theirKeys.length && mineKeys.every((key, index) => key === theirKeys[index])) {
    return "punctuation";
  }
  return "words";
}

/** מיקום כל רצף של ארבע מילים שמופיע פעם אחת בלבד; רצף שחוזר מסומן ב--1. */
function uniqueRuns(keys: string[]): Map<string, number> {
  const seen = new Map<string, number>();
  for (let index = 0; index + ANCHOR_WORDS <= keys.length; index++) {
    const run = keys.slice(index, index + ANCHOR_WORDS).join("\u0001");
    seen.set(run, seen.has(run) ? -1 : index);
  }
  return seen;
}

/**
 * נקודות החיתוך המשותפות לשני הטקסטים, לפי הסדר.
 * עוגן מתקבל רק אם הוא מתקדם בשני הצדדים בקצב דומה: רצף שהועבר למקום אחר בטקסט
 * היה חותך מקטע קצר מול מקטע ארוך מאוד. חיתוך שגוי אינו מקלקל את התוצאה — כל מקטע
 * מיושר במלואו — הוא רק עושה אותה פחות חסכונית, ולכן הכלל הזה שמרני ולא מדויק.
 */
function findAnchors(
  leftKeys: string[],
  rightKeys: string[],
  target: number,
  strictPace = true,
): Array<[number, number]> {
  const inRight = uniqueRuns(rightKeys);
  const inLeft = uniqueRuns(leftKeys);
  const anchors: Array<[number, number]> = [];
  let lastLeft = 0;
  let lastRight = 0;
  for (let index = target; index + ANCHOR_WORDS <= leftKeys.length; index++) {
    if (index - lastLeft < target) continue;
    const run = leftKeys.slice(index, index + ANCHOR_WORDS).join("\u0001");
    if (inLeft.get(run) !== index) continue;
    const match = inRight.get(run);
    if (match === undefined || match < 0 || match <= lastRight) continue;
    const leftStep = index - lastLeft;
    const drift = Math.abs((match - lastRight) - leftStep);
    if (strictPace && drift > Math.max(40, leftStep * 0.35)) continue;
    anchors.push([index, match]);
    lastLeft = index;
    lastRight = match;
  }
  return anchors;
}

/**
 * מיישר את הטקסט הנערך מול הגרסה ומחזיר יחידות: כל מילה זהה היא יחידה, וכל הבדל הוא יחידה.
 * חיבור כל הצדדים השמאליים נותן בדיוק את הטקסט הנערך (בלי רווח בתחילתו), וחיבור
 * הימניים נותן את הגרסה.
 */
export function buildVersionCompare(
  edited: string,
  version: string,
  options: VersionCompareOptions = {},
): VersionCompare {
  const segmentTarget = Math.max(ANCHOR_WORDS, options.segmentTarget ?? DEFAULT_SEGMENT_TARGET);
  const directCells = options.directCells ?? DEFAULT_DIRECT_CELLS;
  const maxSegmentCells = options.maxSegmentCells ?? DEFAULT_MAX_SEGMENT_CELLS;

  const leftTokens = tokensOf(edited);
  const rightTokens = tokensOf(version);

  let cuts: Array<[number, number]> = [];
  if (leftTokens.length * rightTokens.length > directCells) {
    cuts = findAnchors(leftTokens.map(comparableWordKey), rightTokens.map(comparableWordKey), segmentTarget);
  }
  const firstPass: Array<[number, number]> = [[0, 0], ...cuts, [leftTokens.length, rightTokens.length]];

  // מקטע שיצא גדול מדי מפוצל שוב, בלי הדרישה לקצב דומה. זה המקרה שבו קטע שלם קיים רק
  // בצד אחד (המשתמש מחק הפסקה, או שהמנוע החמיץ כמה דקות): הכלל השמרני פוסל שם את כל
  // העוגנים, והמקטע גדל עד שההשוואה כולה נפסלת — אף ששאר הטקסט כמעט זהה.
  const bounds: Array<[number, number]> = [firstPass[0]];
  for (let segment = 0; segment + 1 < firstPass.length; segment++) {
    const [leftFrom, rightFrom] = firstPass[segment];
    const [leftTo, rightTo] = firstPass[segment + 1];
    if ((leftTo - leftFrom) * (rightTo - rightFrom) > maxSegmentCells) {
      const inner = findAnchors(
        leftTokens.slice(leftFrom, leftTo).map(comparableWordKey),
        rightTokens.slice(rightFrom, rightTo).map(comparableWordKey),
        segmentTarget,
        false,
      );
      for (const [leftCut, rightCut] of inner) bounds.push([leftFrom + leftCut, rightFrom + rightCut]);
    }
    bounds.push([leftTo, rightTo]);
  }

  const units: CompareUnit[] = [];
  for (let segment = 0; segment + 1 < bounds.length; segment++) {
    const [leftFrom, rightFrom] = bounds[segment];
    const [leftTo, rightTo] = bounds[segment + 1];
    if ((leftTo - leftFrom) * (rightTo - rightFrom) > maxSegmentCells) return { tooLarge: true, units: [] };
    const aligned = buildAdjudicationUnits(
      leftTokens.slice(leftFrom, leftTo).join(""),
      rightTokens.slice(rightFrom, rightTo).join(""),
      { mergeEqual: false },
    );
    for (const unit of aligned) {
      units.push({
        ...unit,
        id: `unit-${units.length}`,
        leftStart: unit.leftStart + leftFrom,
        leftEnd: unit.leftEnd + leftFrom,
        rightStart: unit.rightStart + rightFrom,
        rightEnd: unit.rightEnd + rightFrom,
        type: classify(unit),
      });
    }
  }
  return { tooLarge: false, units };
}

/** ההבדלים שמוצגים למשתמש. הבדל של רווח בלבד אינו מוצג לעולם; פיסוק — רק אם ביקש. */
export function visibleDifferences(units: readonly CompareUnit[], includePunctuation: boolean): CompareUnit[] {
  return units.filter((unit) => unit.type === "words" || (includePunctuation && unit.type === "punctuation"));
}

/**
 * מחלק את היחידות לפי הגושים שבהם העורך מציג את הטקסט הנערך (מספר המילים בכל גוש),
 * כדי שהגרסה תוצג גוש מול גוש ולא תתרחק מהטקסט שלצידה.
 * יחידה שייכת לגוש שבו נמצאת המילה הראשונה שלה בטקסט הנערך; תוספת בסוף הטקסט — לגוש האחרון.
 */
export function groupUnitsByBlocks(units: readonly CompareUnit[], blockSizes: readonly number[]): CompareUnit[][] {
  if (!blockSizes.length) return units.length ? [[...units]] : [];
  const groups: CompareUnit[][] = blockSizes.map(() => []);
  let block = 0;
  let blockEnd = blockSizes[0];
  for (const unit of units) {
    while (block < blockSizes.length - 1 && unit.leftStart >= blockEnd) {
      block++;
      blockEnd += blockSizes[block];
    }
    groups[block].push(unit);
  }
  return groups;
}

/** הרווח או מעבר השורה שאחרי כל מילה, לפי הסדר. */
function spacesAfterWords(text: string): string[] {
  return tokensOf(text).map((token) => (token.match(/\s*$/) || [""])[0]);
}

/**
 * הטקסט הנערך אחרי שנלקח הנוסח של הגרסה ביחידה אחת. שום דבר אחר אינו משתנה.
 * מחזיר null אם היחידה אינה קיימת או שאין בה הבדל.
 *
 * העימוד שייך למשתמש, ולכן רק המילים מגיעות מהגרסה:
 * - כל רווח ומעבר שורה שהיה בין המילים המוחלפות נשאר במקומו, לפי הסדר;
 * - מעבר שורה שהיה בתוך מילים שנמחקות נשאר, כדי ששתי פסקאות לא יתמזגו;
 * - מעבר שורה שקיים רק בגרסה אינו נכנס: מילים חדשות מופרדות ברווח רגיל.
 */
export function takeVersionWording(edited: string, units: readonly CompareUnit[], unitId: string): string | null {
  const index = units.findIndex((unit) => unit.id === unitId);
  if (index < 0) return null;
  const unit = units[index];
  if (unit.type === "equal") return null;

  const theirWords = unit.rightText.trim() ? unit.rightText.trim().split(/\s+/) : [];
  const mySpaces = spacesAfterWords(unit.leftText);
  const lineBreak = (spaces: string[]) => spaces.find((space) => space.includes("\n"));
  let replacement: string;
  if (mySpaces.length && theirWords.length) {
    // הרווח האחרון של היחידה שמור למילה האחרונה; הרווחים שלפניו מחולקים בין המילים לפי הסדר
    const inner = mySpaces.slice(0, -1);
    const end = mySpaces[mySpaces.length - 1];
    const pieces = theirWords.map((word, at) =>
      at < theirWords.length - 1 ? word + (inner[at] || " ") : word);
    // רווחים פנימיים שלא נמצא להם מקום (בגרסה יש פחות מילים): מעבר שורה שביניהם עובר לסוף
    const dropped = lineBreak(inner.slice(Math.max(0, theirWords.length - 1)));
    replacement = pieces.join("") + (dropped && !end.includes("\n") ? dropped : end);
  } else if (mySpaces.length) {
    replacement = lineBreak(mySpaces) ?? "";
  } else {
    // מילים שקיימות רק בגרסה: נכנסות עם רווח מכל צד שבו יש מילה שכנה
    replacement = theirWords.join(" ");
    const before = units.slice(0, index).map((earlier) => earlier.leftText).join("");
    if (before && !/\s$/.test(before)) replacement = ` ${replacement}`;
    const hasNext = units.slice(index + 1).some((later) => later.leftText);
    if (hasNext) replacement += " ";
  }

  const leading = (edited.match(/^\s*/) || [""])[0];
  return leading + composeCorrectedSideText(units as CompareUnit[], "left", unitId, replacement);
}

/**
 * כמה רווח להוסיף מעל כל גוש של הגרסה, כדי שיתחיל באותו גובה כמו הגוש המקביל בטקסט הנערך.
 *
 * שני הצדדים גוללים יחד, אבל הגושים שלהם אינם באותו גובה (מילים אחרות, שורות שנשברות
 * אחרת), וההפרשים מצטברים: בשיעור של 2,300 מילים נמדד פער של 800 נקודות בסוף, כך
 * שההבדל שנבחר והמילה המקבילה לו לא נראו באותו מסך.
 *
 * הגבהים נמדדים יחסית לגוש הראשון בכל צד. אפשר רק להוסיף רווח, לא להוריד: גוש של
 * הגרסה שגבוה מהמקביל לו דוחף את הבאים אחריו, והפער נסגר בגוש הבא שיש בו מקום.
 */
export function blockTopMargins(naturalTops: readonly number[], peerTops: readonly number[]): number[] {
  const margins: number[] = [];
  let pushed = 0;
  for (let index = 0; index < naturalTops.length; index++) {
    const peer = peerTops[index];
    const gap = index === 0 || peer === undefined || !Number.isFinite(peer)
      ? 0
      : Math.max(0, Math.round(peer - (naturalTops[index] + pushed)));
    margins.push(gap);
    pushed += gap;
  }
  return margins;
}
