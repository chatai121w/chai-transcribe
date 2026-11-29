import type { Page } from '@playwright/test';
import { test, expect, injectAuthSession, mockLocalServer, mockSupabase, MOCK_TRANSCRIPTS } from './helpers';

/*
  העותק המקומי של התמלולים (במסד הנתונים של הדפדפן) מתעדכן מהענן בשלוש דרכים:
  טעינת הרשימה, המשיכה התקופתית, ועדכון בזמן אמת. הענן אינו מכיר את השמע ששמור
  במחשב, ולכן עדכון שמחליף את כל הרשומה מוחק אותו. הבדיקות כאן רצות מול מסד
  הנתונים האמיתי של הדפדפן, ושומרות ששום עדכון מהענן לא ימחק שמע מקומי ולא
  ינתק תמלול מהתיקייה שלו.

  הסקריפטים שרצים בדף נכתבים כמחרוזת: כלי הבדיקה משנה את ‎import()‎ בתוך פונקציה,
  ובמחרוזת הוא נשאר כמו שהוא.
*/

const USER_ID = MOCK_TRANSCRIPTS[0].user_id;
const TARGET = 'tr-002';
const FOLDER_ID = 'folder-keep';

type LocalRow = { hasAudio: boolean; audioSize: number; folderId: string | null; title: string; dirty: boolean } | null;

function readLocalRow(page: Page): Promise<LocalRow> {
  return page.evaluate(`(async () => {
    const { db } = await import('/src/lib/localDb.ts');
    const row = await db.transcripts.get(${JSON.stringify(TARGET)});
    if (!row) return null;
    return {
      hasAudio: row.audio_blob instanceof Blob,
      audioSize: row.audio_blob ? row.audio_blob.size : 0,
      folderId: row.folder_id ?? null,
      title: row.title,
      dirty: row._dirty === true,
    };
  })()`) as Promise<LocalRow>;
}

function storeLocalAudio(page: Page): Promise<void> {
  return page.evaluate(`(async () => {
    const { db } = await import('/src/lib/localDb.ts');
    await db.transcripts.update(${JSON.stringify(TARGET)}, { audio_blob: new Blob(['local-audio-bytes'], { type: 'audio/wav' }) });
  })()`) as Promise<void>;
}

/** עריכה מקומית שעוד לא עלתה לענן — כמו שמירה שנעשתה בלי חיבור לרשת. */
function storePendingEdit(page: Page, title: string, updatedAt: string): Promise<void> {
  return page.evaluate(`(async () => {
    const { db } = await import('/src/lib/localDb.ts');
    await db.transcripts.update(${JSON.stringify(TARGET)}, {
      title: ${JSON.stringify(title)}, updated_at: ${JSON.stringify(updatedAt)}, _dirty: true,
    });
  })()`) as Promise<void>;
}

/** מריץ סבב סנכרון מלא אחד, בלי להמתין להפוגה שבין הסבבים. */
function runFullSync(page: Page): Promise<void> {
  return page.evaluate(`(async () => {
    const { syncAll } = await import('/src/lib/syncEngine.ts');
    sessionStorage.removeItem('__sync_last_at__');
    await syncAll(${JSON.stringify(USER_ID)});
  })()`) as Promise<void>;
}

test.describe('העותק המקומי של התמלולים — עדכון מהענן', () => {
  let cloudTitle: string;
  let cloudUpdatedAt: string;
  let otherTitle: string;
  let writes: string[];

  test.beforeEach(async ({ page }) => {
    cloudTitle = 'שם ראשון בענן';
    cloudUpdatedAt = '2026-11-01T10:00:00.000Z';
    otherTitle = 'תמלול אחר';
    writes = [];
    // הסנכרון ברקע מושבת, כדי שכל בדיקה תפעיל אותו בעצמה ברגע ידוע
    await page.addInitScript(() => sessionStorage.setItem('__sync_last_at__', String(Date.now() + 3_600_000)));
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await page.route('**/rest/v1/transcripts**', (route) => {
      if (route.request().method() !== 'GET') {
        writes.push(route.request().postData() || '');
        return route.fulfill({ status: 200, json: {} });
      }
      return route.fulfill({
        status: 200,
        json: MOCK_TRANSCRIPTS.map((item) => item.id === TARGET
          ? { ...item, title: cloudTitle, folder_id: FOLDER_ID, folder: 'תיקייה לשמירה', updated_at: cloudUpdatedAt }
          : { ...item, title: otherTitle, updated_at: `2026-10-01T10:00:00.${String(otherTitle.length).padStart(3, '0')}Z` }),
      });
    });
    // מסך התיקיות ולא העורך: העורך שומר את התמלול הפתוח מעצמו זמן קצר אחרי הטעינה,
    // ואם הטעינה החוזרת נופלת בדיוק על השמירה הזאת, הרשומה נשארת "ממתינה להעלאה"
    // והעדכון מהענן מדלג עליה בצדק. כך נכשלה הבדיקה פעם אחת בהרצה מלאה ועמוסה.
    await page.goto('/folders');
    // מחכים שהרשימה מהענן תישמר בעותק המקומי
    await expect.poll(async () => (await readLocalRow(page))?.title, { timeout: 30_000 }).toBe('שם ראשון בענן');
    await storeLocalAudio(page);
    expect((await readLocalRow(page))?.hasAudio).toBe(true);
  });

  test('טעינה חוזרת של הרשימה מעדכנת את השם ושומרת על השמע ועל התיקייה', async ({ page }) => {
    cloudTitle = 'שם שעודכן בענן';
    cloudUpdatedAt = '2026-11-02T10:00:00.000Z';
    await page.reload();
    // השם החדש בעותק המקומי מוכיח שהעדכון מהענן אכן נכתב
    await expect.poll(async () => (await readLocalRow(page))?.title, { timeout: 30_000 }).toBe('שם שעודכן בענן');

    const row = await readLocalRow(page);
    expect(row?.hasAudio, 'השמע המקומי נמחק בעדכון מהענן').toBe(true);
    expect(row?.audioSize).toBe('local-audio-bytes'.length);
    expect(row?.folderId).toBe(FOLDER_ID);
  });

  test('המשיכה התקופתית מעדכנת את השם ושומרת על השמע ועל התיקייה', async ({ page }) => {
    cloudTitle = 'שם מהמשיכה התקופתית';
    cloudUpdatedAt = '2026-11-03T10:00:00.000Z';
    await page.evaluate(`(async () => {
      const { db } = await import('/src/lib/localDb.ts');
      const { syncTranscriptsDown } = await import('/src/lib/syncEngine.ts');
      await db.syncMeta.delete('transcripts');
      await syncTranscriptsDown(${JSON.stringify(USER_ID)});
    })()`);

    const row = await readLocalRow(page);
    expect(row?.title).toBe('שם מהמשיכה התקופתית');
    expect(row?.hasAudio, 'השמע המקומי נמחק במשיכה התקופתית').toBe(true);
    expect(row?.folderId, 'שיוך התיקייה נמחק במשיכה התקופתית').toBe(FOLDER_ID);
  });

  test('עריכה שנעשתה בלי רשת אינה נדרסת בטעינה חוזרת, ונשארת על המסך', async ({ page }) => {
    await storePendingEdit(page, 'שם שנערך בלי רשת', '2026-11-04T10:00:00.000Z');
    otherTitle = 'סימן שהעדכון מהענן נכתב';
    await page.reload();
    // התמלול האחר התעדכן בעותק המקומי — כלומר העדכון מהענן רץ עד הסוף
    await expect.poll(() => page.evaluate(`(async () => {
      const { db } = await import('/src/lib/localDb.ts');
      return (await db.transcripts.get('tr-001'))?.title;
    })()`), { timeout: 30_000 }).toBe('סימן שהעדכון מהענן נכתב');

    const row = await readLocalRow(page);
    expect(row?.title, 'העריכה המקומית נדרסה בגרסה הישנה שבענן').toBe('שם שנערך בלי רשת');
    expect(row?.dirty).toBe(true);
    expect(row?.hasAudio).toBe(true);
    // ועל המסך: העורך פותח את התמלול האחרון, ומציג את השם שנערך ולא את הישן שבענן
    await page.goto('/text-editor');
    await expect(page.getByText('שם שנערך בלי רשת').first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText('שם ראשון בענן')).toHaveCount(0);
  });

  test('הסנכרון מעלה לענן עריכה שממתינה, ולא מעלה תמלול ששמור במחשב בלבד', async ({ page }) => {
    await storePendingEdit(page, 'שם שנערך בלי רשת', '2026-11-04T10:00:00.000Z');
    await page.evaluate(`(async () => {
      const { db } = await import('/src/lib/localDb.ts');
      await db.transcripts.put({
        id: 'private-local', user_id: ${JSON.stringify(USER_ID)}, text: 'הקלטה פרטית', engine: 'local',
        tags: [], notes: '', title: 'נשאר במחשב בלבד', folder: '', category: '', is_favorite: false,
        audio_file_path: null, created_at: '2026-11-04T09:00:00.000Z', updated_at: '2026-11-04T09:00:00.000Z',
        local_only: true, _dirty: true, _deleted: false,
      });
    })()`);
    writes.length = 0;
    await runFullSync(page);

    expect(writes.some((body) => body.includes('שם שנערך בלי רשת')), 'העריכה הממתינה לא נשלחה לענן').toBe(true);
    expect(writes.some((body) => body.includes('נשאר במחשב בלבד')), 'תמלול "במחשב בלבד" נשלח לענן').toBe(false);
    expect(writes.some((body) => body.includes('audio_blob') || body.includes('local_only'))).toBe(false);
    expect((await readLocalRow(page))?.dirty).toBe(false);
  });

  test('כשבענן יש גרסה חדשה יותר, העריכה הישנה מהמחשב לא דורסת אותה', async ({ page }) => {
    await storePendingEdit(page, 'עריכה ישנה מהמחשב', '2026-10-20T10:00:00.000Z');
    cloudTitle = 'גרסה חדשה ממכשיר אחר';
    cloudUpdatedAt = '2026-11-06T10:00:00.000Z';
    writes.length = 0;
    await runFullSync(page);
    expect(writes.some((body) => body.includes('עריכה ישנה מהמחשב')), 'גרסה ישנה נשלחה ודרסה את הענן').toBe(false);

    // הסבב הבא מעדכן את העותק המקומי מהענן
    await page.evaluate(`(async () => {
      const { db } = await import('/src/lib/localDb.ts');
      const { syncTranscriptsDown } = await import('/src/lib/syncEngine.ts');
      await db.syncMeta.delete('transcripts');
      await syncTranscriptsDown(${JSON.stringify(USER_ID)});
    })()`);
    const row = await readLocalRow(page);
    expect(row?.title).toBe('גרסה חדשה ממכשיר אחר');
    expect(row?.dirty).toBe(false);
    expect(row?.hasAudio).toBe(true);
  });
});
