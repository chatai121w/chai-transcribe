/*
  טעינת רשימת התמלולים מהענן בעמודים.

  עד עכשיו נטענו מהענן רק 100 התמלולים החדשים, ותמלולים ישנים יותר הופיעו לרגע
  (מהעותק שבמחשב) ונעלמו. כאן נמצאות ההחלטות של הטעינה בעמודים, כדי שהקוד
  שמבצע את הבקשות לענן יהיה דק, וכדי שאפשר יהיה לבדוק אותן בלי ענן.

  הכלל העליון: רק העמוד הראשון (החדשים ביותר) משמש לבדיקת "נמחק בענן", בדיוק
  כמו קודם. העמודים הישנים שנטענים אחריו ברקע רק מוסיפים — למסך ולמחשב — ולעולם
  לא מוחקים שום דבר. כך טעינה ארוכה ברקע (שבמהלכה אפשר להתנתק, להחליף משתמש או
  להעלות תמלול שנשמר בלי רשת) אינה יכולה לגרום לאבדן של שום רשומה.
*/

/** כמה תמלולים בכל בקשה. חייב להישאר עד 1,000, המגבלה של שירות הענן לבקשה אחת. */
export const CLOUD_PAGE_SIZE = 500;

/** תקרת בטיחות: מספר העמודים המרבי בטעינה אחת (כולל הראשון). */
export const CLOUD_MAX_PAGES = 40;

export type CloudListRow = { id: string; created_at: string; updated_at?: string | null };

/** למה נעצרה טעינת העמודים הישנים. בכל המקרים התוצאה זהה: מפסיקים להוסיף. */
export type OlderPagesStopReason = 'short' | 'no-progress' | 'cap' | 'failed' | 'not-wanted';

export type NextPageDecision =
  | { continue: true; cursor: string }
  | { continue: false; reason: 'short' | 'no-progress' | 'cap' };

function createdAtMs(row: Pick<CloudListRow, 'created_at'>): number {
  return new Date(row.created_at).getTime();
}

/** מהחדש לישן. מיון יציב: רשומות עם אותו זמן יצירה שומרות על הסדר שלהן. */
export function sortNewestFirst<T extends CloudListRow>(rows: T[]): T[] {
  return [...rows].sort((a, b) => {
    const diff = createdAtMs(b) - createdAtMs(a);
    if (Number.isFinite(diff)) return diff;
    // זמן שאי אפשר לפענח: נופלים להשוואת המחרוזת, כמו שהקוד עשה עד עכשיו
    return (b.created_at || '').localeCompare(a.created_at || '');
  });
}

/*
  החלון של בדיקת "נמחק בענן" אחרי העמוד הראשון — אותו חלון כמו בקוד הקודם.
  עמוד מלא אינו כל הרשימה: תמלול ישן ממנו לא נמחק, הוא רק מחוץ לחלון, ולכן
  החלון מתחיל בזמן היצירה של הרשומה הישנה ביותר בעמוד. עמוד שאינו מלא הוא כל
  הרשימה, ואז אין חלון (null).
  הערך הזה גם קובע אם יש עמודים ישנים יותר לטעון: null פירושו שאין.
*/
export function firstPageWindowStart(page: CloudListRow[]): string | null {
  return page.length >= CLOUD_PAGE_SIZE ? page[page.length - 1].created_at : null;
}

/*
  טעינה חוזרת של העמוד הראשון בלבד (אחרי שעמודים ישנים כבר נוספו למסך).
  firstPageList היא הרשימה שנבנתה מהעמוד הראשון, בדיוק כמו קודם. רשומות שעל
  המסך וישנות מהחלון נשארות רק אם עמודי הרקע הביאו אותן מהענן בכניסה הזאת
  (fromOlderPages). רשומה ישנה שנמצאת על המסך רק כי יש לה עותק במחשב אינה
  נשארת: ייתכן שנמחקה בענן ממכשיר אחר, ואף אחד לא בדק אותה. בלי ההבחנה הזאת
  תמלול שנמחק היה חוזר למסך בכל טעינה, ועריכה שלו הייתה יוצרת אותו מחדש בענן.
  רשומה בתוך החלון שחסרה בעמוד נעלמת, כמו קודם.
  הגבול זהה לבדיקת המחיקה מהמחשב (idsDeletedInCloud מוחקת מה שזמן היצירה שלו
  גדול או שווה לתחילת החלון), כדי שהמסך והמחשב יסכימו.
  בלי חלון (העמוד לא מלא) מוחזרת firstPageList עצמה, בלי שום שינוי.
*/
export function keepOlderRowsOnReload<T extends CloudListRow>(
  firstPageList: T[],
  current: T[],
  windowStart: string | null,
  fromOlderPages: ReadonlySet<string>,
): T[] {
  if (windowStart === null) return firstPageList;
  const start = new Date(windowStart).getTime();
  // תחילת חלון שאי אפשר לפענח: אין לנו דרך לדעת מה ישן, ולכן לא שומרים כלום (כמו קודם)
  if (!Number.isFinite(start)) return firstPageList;
  const shown = new Set(firstPageList.map(row => row.id));
  const older = current.filter(row =>
    !shown.has(row.id) && fromOlderPages.has(row.id) && !(createdAtMs(row) >= start));
  if (older.length === 0) return firstPageList;
  return sortNewestFirst([...firstPageList, ...older]);
}

/*
  הוספת עמוד ישן לרשימה שעל המסך.
  רק מוסיפה: רשומה שכבר על המסך (מהעמוד הראשון, מעדכון חי או משמירה) נשארת
  כמו שהיא, כי היא חדשה לפחות כמו הגרסה מהעמוד הישן, שנטען קודם. מזהים שאינם
  על המסך מתווספים, והרשימה נשארת ממוינת מהחדש לישן. שום רשומה לא יורדת.
  כשאין מה להוסיף מוחזרת הרשימה עצמה, כדי לא לרנדר סתם.
  removed: מזהים שנמחקו בזמן הטעינה. עמוד שיצא לדרך לפני המחיקה עוד מכיל אותם,
  ובלי הסינון הזה תמלול שנמחק היה חוזר למסך.
*/
export function appendOlderPage<T extends CloudListRow>(
  current: T[],
  page: T[],
  removed: ReadonlySet<string> = new Set(),
): T[] {
  const shown = new Set(current.map(row => row.id));
  const added: T[] = [];
  for (const row of page) {
    if (shown.has(row.id) || removed.has(row.id)) continue;
    shown.add(row.id);
    added.push(row);
  }
  if (added.length === 0) return current;
  return sortNewestFirst([...current, ...added]);
}

/*
  מזהים שאסור למחוק מהמחשב בבדיקת "נמחק בענן" של הטעינה הזאת, גם אם הם חסרים
  בתשובה מהענן: רשומות שהמתינו להעלאה ברגע שהבקשה יצאה.
  התקלה שזה מונע: תמלול שנשמר בלי רשת, עם שמע ששמור רק במחשב, עולה לענן בזמן
  שהתשובה עוד בדרך. התשובה נוצרה לפני ההעלאה ולכן הוא חסר בה, אבל כשהיא מגיעה
  הוא כבר אינו מסומן "ממתין" — והבדיקה הייתה מוחקת אותו מהמחשב יחד עם השמע.
  הרשימה נקראת מהמחשב לפני הבקשה, ולכן היא משקפת את המצב ברגע שהבקשה יצאה.
*/
export function idsPendingWhenRequested(
  localRows: ReadonlyArray<{ id: string; _dirty?: boolean; local_only?: boolean }>,
): string[] {
  return localRows.filter(row => row._dirty || row.local_only).map(row => row.id);
}

/** כמה מזהים בעמוד עוד לא נטענו קודם. */
export function countNewIds(page: Array<Pick<CloudListRow, 'id'>>, loadedIds: Set<string>): number {
  return new Set(page.filter(row => !loadedIds.has(row.id)).map(row => row.id)).size;
}

/*
  האם לבקש עמוד נוסף, ומאיפה.
  ממשיכים לפי זמן היצירה של הרשומה האחרונה (קטן או שווה), ולא לפי דילוג על מספר
  שורות: רשומה חדשה או מחיקה בזמן הטעינה היו מזיזות את הדילוג ומפילות רשומה בין
  העמודים. רשומות שחוזרות בגבול בין עמודים מסוננות לפי המזהה.
  העצירה כשעמוד לא הוסיף אף מזהה חדש חשובה גם לתחליפים בבדיקות הדפדפן, שמחזירים
  תמיד את אותה רשימה — בלעדיה הלולאה לא הייתה נגמרת.
  מגבלה ידועה: אם יותר מ-500 רשומות נוצרו באותו רגע בדיוק (למשל ייבוא בפקודה
  אחת), העמוד הבא מחזיר את אותן רשומות, והטעינה נעצרת שם. לא אובד שום דבר —
  הרשומות הישנות יותר פשוט לא נוספות למסך מהענן.
*/
export function nextPageDecision({
  page,
  newIds,
  pagesLoaded,
}: {
  page: CloudListRow[];
  newIds: number;
  pagesLoaded: number;
}): NextPageDecision {
  if (page.length < CLOUD_PAGE_SIZE) return { continue: false, reason: 'short' };
  if (newIds === 0) return { continue: false, reason: 'no-progress' };
  if (pagesLoaded >= CLOUD_MAX_PAGES) return { continue: false, reason: 'cap' };
  return { continue: true, cursor: page[page.length - 1].created_at };
}

/*
  הלולאה של העמודים הישנים, אחרי עמוד ראשון מלא.
  stillWanted נבדקת לפני כל בקשה ולפני כל הוספה: אם המשתמש התחלף או התנתק, או
  שאין עוד רכיב שמשתמש ברשימה — עוצרים מיד בלי לגעת בכלום.
  addPage מקבלת רק עמוד שיש בו מזהים חדשים, ורק מוסיפה. עמוד ריק או עמוד שכולו
  כבר נטען מסיים את הלולאה בלי שום תוצאת לוואי.
*/
export async function loadOlderCloudPages<T extends CloudListRow>({
  firstPage,
  fetchPage,
  stillWanted,
  addPage,
}: {
  firstPage: T[];
  fetchPage: (cursor: string) => Promise<T[]>;
  stillWanted: () => Promise<boolean>;
  addPage: (page: T[]) => Promise<void>;
}): Promise<{ reason: OlderPagesStopReason; pagesLoaded: number; error?: unknown }> {
  const loadedIds = new Set(firstPage.map(row => row.id));
  let pagesLoaded = 1;
  let decision = nextPageDecision({ page: firstPage, newIds: loadedIds.size, pagesLoaded });
  try {
    while (decision.continue) {
      if (!(await stillWanted())) return { reason: 'not-wanted', pagesLoaded };
      const page = await fetchPage(decision.cursor);
      pagesLoaded++;
      const newIds = countNewIds(page, loadedIds);
      if (newIds > 0) {
        if (!(await stillWanted())) return { reason: 'not-wanted', pagesLoaded };
        page.forEach(row => loadedIds.add(row.id));
        await addPage(page);
      }
      decision = nextPageDecision({ page, newIds, pagesLoaded });
    }
    return { reason: decision.reason, pagesLoaded };
  } catch (error) {
    return { reason: 'failed', pagesLoaded, error };
  }
}
