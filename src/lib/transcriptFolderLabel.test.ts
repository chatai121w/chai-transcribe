/**
 * בדיקות לכיתוב התיקייה של תמלול.
 *
 * מה שנבדק בעיקר: השם העדכני מטבלת התיקיות קודם לטקסט הישן, ותמלול
 * שהתיקייה שלו נמחקה לא נעלם אלא מסומן כיתום.
 */
import { describe, expect, it } from 'vitest';
import { folderLabelFor, folderLabels, transcriptsByTreeFolder, type FolderTreeLike } from './transcriptFolderLabel';
import type { FolderNode } from '@/hooks/useFolderTree';

const FOLDERS = [
  { id: 'root', name: 'שיעורים', parent_id: null },
  { id: 'child', name: 'גמרא', parent_id: 'root' },
  { id: 'grand', name: 'בבא מציעא', parent_id: 'child' },
];

describe('כיתוב תיקייה לתמלול', () => {
  it('תיקייה ראשית', () => {
    expect(folderLabelFor({ folder_id: 'root' }, FOLDERS)).toEqual({ label: 'שיעורים', orphan: false, hasFolder: true });
  });

  it('תיקייה מקוננת: נתיב מהשורש', () => {
    expect(folderLabelFor({ folder_id: 'child' }, FOLDERS).label).toBe('שיעורים / גמרא');
    expect(folderLabelFor({ folder_id: 'grand' }, FOLDERS).label).toBe('שיעורים / גמרא / בבא מציעא');
  });

  it('השם מהטבלה קודם לטקסט הישן, שאולי לא עודכן אחרי שינוי שם', () => {
    expect(folderLabelFor({ folder_id: 'root', folder: 'שם ישן' }, FOLDERS).label).toBe('שיעורים');
  });

  it('בלי מזהה: הטקסט הישן אם יש, אחרת "ללא תיקייה"', () => {
    expect(folderLabelFor({ folder: '  ישן  ' }, FOLDERS)).toEqual({ label: 'ישן', orphan: false, hasFolder: true });
    expect(folderLabelFor({ folder_id: null, folder: '' }, FOLDERS)).toEqual({ label: 'ללא תיקייה', orphan: false, hasFolder: false });
    expect(folderLabelFor({}, FOLDERS)).toEqual({ label: 'ללא תיקייה', orphan: false, hasFolder: false });
  });

  it('תיקייה שנמחקה: יתום, עם הטקסט הישן או "ללא תיקייה"', () => {
    expect(folderLabelFor({ folder_id: 'gone', folder: 'ישן' }, FOLDERS)).toEqual({ label: 'ישן', orphan: true, hasFolder: true });
    expect(folderLabelFor({ folder_id: 'gone' }, FOLDERS)).toEqual({ label: 'ללא תיקייה', orphan: true, hasFolder: false });
    expect(folderLabelFor({ folder_id: 'root' }, [])).toEqual({ label: 'ללא תיקייה', orphan: true, hasFolder: false });
  });

  it('אב שנמחק באמצע השרשרת: הנתיב נעצר במה שקיים', () => {
    expect(folderLabelFor({ folder_id: 'x' }, [{ id: 'x', name: 'בן', parent_id: 'missing' }]).label).toBe('בן');
  });

  it('מעגל בשרשרת האבות לא תוקע את החישוב', () => {
    const loop = [
      { id: 'a', name: 'א', parent_id: 'b' },
      { id: 'b', name: 'ב', parent_id: 'a' },
    ];
    expect(folderLabelFor({ folder_id: 'a' }, loop).label).toBe('ב / א');
    expect(folderLabelFor({ folder_id: 's' }, [{ id: 's', name: 'עצמי', parent_id: 's' }]).label).toBe('עצמי');
  });

  it('מקבל את התיקיות בצורה שבה עץ התיקיות מחזיר אותן', () => {
    const node: FolderNode = {
      id: 'n', user_id: 'u', parent_id: null, name: 'מהעץ', color: null, emoji: null, pinned: false,
      position: 0, drive_folder_id: null, drive_folder_name: null, drive_synced_at: null, created_at: '', updated_at: '',
    };
    expect(folderLabelFor({ folder_id: 'n' }, [node]).label).toBe('מהעץ');
  });
});

describe('כיתובים לכל הרשימה', () => {
  it('מפה לפי מזהה התמלול', () => {
    const labels = folderLabels(
      [
        { id: 't1', folder_id: 'child' },
        { id: 't2', folder_id: 'gone', folder: 'ישן' },
        { id: 't3' },
      ],
      FOLDERS,
    );
    expect(labels.size).toBe(3);
    expect(labels.get('t1')).toEqual({ label: 'שיעורים / גמרא', orphan: false, hasFolder: true });
    expect(labels.get('t2')).toEqual({ label: 'ישן', orphan: true, hasFolder: true });
    expect(labels.get('t3')).toEqual({ label: 'ללא תיקייה', orphan: false, hasFolder: false });
  });

  it('רשימה ריקה מחזירה מפה ריקה', () => {
    expect(folderLabels([], FOLDERS).size).toBe(0);
  });
});

describe('חלוקה לפי העץ שנבנה בפועל', () => {
  const node = (id: string, children: FolderTreeLike[] = []): FolderTreeLike => ({ id, children });
  const TREE = [node('root', [node('child')])];

  it('תמלול בתיקייה שבעץ נמצא בה, גם בתיקייה מקוננת', () => {
    const map = transcriptsByTreeFolder([{ id: 'a', folder_id: 'root' }, { id: 'b', folder_id: 'child' }], TREE);
    expect(map.get('root')?.map((t) => t.id)).toEqual(['a']);
    expect(map.get('child')?.map((t) => t.id)).toEqual(['b']);
  });

  it('תיקייה שקיימת ברשימה אבל לא בעץ (אב שנמחק, מעגל): התמלול תחת "ללא תיקייה" ולא נעלם', () => {
    // "orphan-child" ו-"loop" קיימות ברשימת התיקיות, אבל העץ נבנה מהשורש ולכן הן לא בו
    const labels = folderLabels(
      [{ id: 'p', folder_id: 'orphan-child' }, { id: 'l', folder_id: 'loop' }],
      [{ id: 'orphan-child', name: 'בן', parent_id: 'missing' }, { id: 'loop', name: 'מעגל', parent_id: 'loop' }],
    );
    expect(labels.get('p')?.orphan).toBe(false);
    const map = transcriptsByTreeFolder(
      [{ id: 'none' }, { id: 'p', folder_id: 'orphan-child' }, { id: 'l', folder_id: 'loop' }, { id: 'gone', folder_id: 'deleted' }],
      TREE,
    );
    expect(map.get(null)?.map((t) => t.id)).toEqual(['none', 'p', 'l', 'gone']);
    expect(map.has('orphan-child')).toBe(false);
  });

  it('עץ ריק: הכול תחת "ללא תיקייה"', () => {
    expect(transcriptsByTreeFolder([{ id: 'a', folder_id: 'root' }], []).get(null)?.length).toBe(1);
  });
});
