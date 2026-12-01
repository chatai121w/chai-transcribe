/**
 * בדיקות לרשימת הלשוניות של העורך ולמיזוג שלה עם הגדרות שמורות.
 *
 * מה שנבדק בעיקר: לשונית "לשון הקודש" כבר לא נמחקת, ומשתמשים קיימים (במחשב ובענן)
 * מקבלים אותה בסוף השורה, גלויה, בלי שהסדר וההסתרות שבחרו ישתנו.
 */
import { beforeEach, describe, expect, it } from 'vitest';
import { getDefaultTabConfig, loadTabSettings, saveTabSettings } from '@/components/TabSettingsManager';
import {
  EDITOR_TAB_IDS,
  EDITOR_TABS,
  defaultTabSettings,
  keepValidTabIds,
  reconcileTabSettings,
} from './editorTabs';

// ההגדרה ששמורה היום אצל משתמשים קיימים: הרשימה הישנה, בלי לשון הקודש.
const OLD_SAVED_ORDER = [
  'player', 'speakers', 'templates', 'ai', 'pipeline', 'prompts',
  'ollama', 'vocab', 'summary', 'analytics', 'compare', 'history',
];

describe('רשימה אחת של לשוניות', () => {
  it('לשון הקודש היא חלק מהרשימה התקפה', () => {
    expect(EDITOR_TAB_IDS).toContain('loshon');
  });

  it('לכל לשונית מזהה אחד בלבד, וכל לשונית ישנה עדיין קיימת', () => {
    expect(new Set(EDITOR_TAB_IDS).size).toBe(EDITOR_TAB_IDS.length);
    for (const id of OLD_SAVED_ORDER) expect(EDITOR_TAB_IDS).toContain(id);
    expect(EDITOR_TABS.find((tab) => tab.id === 'loshon')?.label).toBe('לשון הקודש');
  });

  it('ברירת המחדל (וגם איפוס) מציגה את כל הלשוניות, כולל לשון הקודש', () => {
    const defaults = defaultTabSettings();
    expect(defaults.order).toEqual([...EDITOR_TAB_IDS]);
    expect(defaults.visible).toContain('loshon');
  });

  it('שינוי של ברירת המחדל שהוחזרה אינו משנה את הרשימה עצמה', () => {
    defaultTabSettings().order.push('זבל');
    expect(defaultTabSettings().order).not.toContain('זבל');
  });
});

describe('ניקוי מזהים', () => {
  it('לשוניות שבוטלו וערכים פגומים נמחקים', () => {
    expect(keepValidTabIds(['player', 'ab', 'edit', 'learning', 42, null, 'loshon'])).toEqual(['player', 'loshon']);
  });

  it('ערך שאינו רשימה הופך לרשימה ריקה', () => {
    expect(keepValidTabIds(undefined)).toEqual([]);
    expect(keepValidTabIds('player')).toEqual([]);
  });
});

describe('הגדרה שמורה במחשב (טעינה, שמירה ואיפוס)', () => {
  beforeEach(() => localStorage.clear());

  it('משתמש קיים במחשב מקבל את לשון הקודש בסוף, והתוצאה נשמרת', () => {
    localStorage.setItem('tab_settings', JSON.stringify({ visible: OLD_SAVED_ORDER, order: OLD_SAVED_ORDER }));
    const loaded = loadTabSettings();
    expect(loaded.order).toEqual([...OLD_SAVED_ORDER, 'loshon']);
    expect(loaded.visible).toContain('loshon');
    expect(JSON.parse(localStorage.getItem('tab_settings') || '{}').order).toContain('loshon');
  });

  it('שמירה אינה מוחקת את לשון הקודש', () => {
    saveTabSettings(['player', 'loshon'], ['loshon', 'player', 'ab']);
    expect(JSON.parse(localStorage.getItem('tab_settings') || '{}')).toEqual({
      visible: ['player', 'loshon'],
      order: ['loshon', 'player'],
    });
  });

  it('איפוס מחזיר את לשון הקודש', () => {
    expect(getDefaultTabConfig().visible).toContain('loshon');
    expect(getDefaultTabConfig().order).toContain('loshon');
  });
});

describe('מיזוג הגדרה שמורה', () => {
  it('משתמש קיים: לשון הקודש מתווספת בסוף, גלויה', () => {
    const merged = reconcileTabSettings({ visible: OLD_SAVED_ORDER, order: OLD_SAVED_ORDER });
    expect(merged.order).toEqual([...OLD_SAVED_ORDER, 'loshon']);
    expect(merged.visible).toEqual([...OLD_SAVED_ORDER, 'loshon']);
  });

  it('הסדר שהמשתמש בחר והלשוניות שהסתיר נשמרים', () => {
    const order = ['history', ...OLD_SAVED_ORDER.filter((id) => id !== 'history')];
    const visible = order.filter((id) => id !== 'ollama' && id !== 'summary');
    const merged = reconcileTabSettings({ visible, order });
    expect(merged.order).toEqual([...order, 'loshon']);
    expect(merged.visible).not.toContain('ollama');
    expect(merged.visible).not.toContain('summary');
    expect(merged.visible).toContain('loshon');
  });

  it('לשון הקודש שהמשתמש הסתיר אחרי התיקון נשארת מוסתרת', () => {
    const order = [...OLD_SAVED_ORDER, 'loshon'];
    const merged = reconcileTabSettings({ visible: OLD_SAVED_ORDER, order });
    expect(merged.visible).not.toContain('loshon');
    expect(merged.order).toEqual(order);
  });

  it('לשונית שהופעלה בלי מקום בסדר מקבלת מקום בסוף ולא נמחקת', () => {
    // כך זה נראה אחרי שהמשתמש הפעיל את לשון הקודש בגרסה הקודמת
    const merged = reconcileTabSettings({ visible: [...OLD_SAVED_ORDER, 'loshon'], order: OLD_SAVED_ORDER });
    expect(merged.visible).toContain('loshon');
    expect(merged.order[merged.order.length - 1]).toBe('loshon');
  });

  it('לשוניות שבוטלו נמחקות גם מהסדר וגם מהגלויות', () => {
    const merged = reconcileTabSettings({
      visible: ['ab', ...OLD_SAVED_ORDER, 'loshon', 'learning'],
      order: ['edit', ...OLD_SAVED_ORDER, 'ab', 'loshon'],
    });
    expect(merged.order).toEqual([...OLD_SAVED_ORDER, 'loshon']);
    expect(merged.visible).toEqual([...OLD_SAVED_ORDER, 'loshon']);
  });

  it('הגדרה שכבר מעודכנת יוצאת בדיוק כמו שנכנסה', () => {
    const saved = defaultTabSettings();
    expect(reconcileTabSettings(saved)).toEqual(saved);
  });

  it('אינו משנה את ההגדרה שהתקבלה', () => {
    const order = [...OLD_SAVED_ORDER];
    reconcileTabSettings({ visible: order, order });
    expect(order).toEqual(OLD_SAVED_ORDER);
  });
});
