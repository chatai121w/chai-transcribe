/**
 * כיתוב התיקייה של תמלול, לתצוגה בלבד.
 *
 * יש שתי שיטות תיקיות במקביל: טקסט חופשי ישן בשדה folder, וטבלת תיקיות עם
 * מזהה (folder_id) ותיקיות בתוך תיקיות. הטקסט הישן לא מתעדכן כשמשנים שם
 * לתיקייה בטבלה, ולכן השם מהטבלה תמיד קודם לו.
 */

export interface FolderLabelTranscript {
  id?: string;
  folder_id?: string | null;
  folder?: string | null;
}

/** השדות של תיקייה שצריך כאן — תואמים ל-FolderNode שבעץ התיקיות. */
export interface FolderLabelFolder {
  id: string;
  name: string;
  parent_id?: string | null;
}

export interface FolderLabel {
  label: string;
  /** יש מזהה תיקייה, אבל התיקייה לא נמצאה (נמחקה, או שהעץ עוד לא נטען). */
  orphan: boolean;
  /**
   * יש תיקייה אמיתית: מהטבלה, או טקסט תיקייה ישן. כשאין, הכיתוב הוא "ללא תיקייה",
   * ומי שמחפש צריך לדעת את זה בלי להשוות מחרוזות — אחרת חיפוש של "לא" מוצא אותו.
   */
  hasFolder: boolean;
}

export const NO_FOLDER_LABEL = "ללא תיקייה";

function legacyOrNone(transcript: FolderLabelTranscript, orphan: boolean): FolderLabel {
  const legacy = transcript.folder?.trim();
  return legacy ? { label: legacy, orphan, hasFolder: true } : { label: NO_FOLDER_LABEL, orphan, hasFolder: false };
}

function pathLabel(id: string, byId: ReadonlyMap<string, FolderLabelFolder>): string | null {
  const names: string[] = [];
  // נתונים פגומים יכולים ליצור תיקייה שהיא אב של עצמה; בלי השמירה הזאת הלולאה לא נגמרת
  const seen = new Set<string>();
  let current = byId.get(id);
  if (!current) return null;
  while (current && !seen.has(current.id)) {
    seen.add(current.id);
    names.unshift(current.name);
    current = current.parent_id ? byId.get(current.parent_id) : undefined;
  }
  return names.join(" / ");
}

function labelWithIndex(transcript: FolderLabelTranscript, byId: ReadonlyMap<string, FolderLabelFolder>): FolderLabel {
  const folderId = transcript.folder_id;
  if (!folderId) return legacyOrNone(transcript, false);
  const path = pathLabel(folderId, byId);
  if (path !== null) return { label: path, orphan: false, hasFolder: true };
  return legacyOrNone(transcript, true);
}

function indexFolders(folders: ReadonlyArray<FolderLabelFolder>): Map<string, FolderLabelFolder> {
  return new Map(folders.map((folder) => [folder.id, folder]));
}

export function folderLabelFor(
  transcript: FolderLabelTranscript,
  folders: ReadonlyArray<FolderLabelFolder>,
): FolderLabel {
  return labelWithIndex(transcript, indexFolders(folders));
}

/** כיתוב לכל תמלול לפי המזהה שלו — מחושב פעם אחת לכל הרשימה ולא בכל שורה. */
export function folderLabels(
  transcripts: ReadonlyArray<FolderLabelTranscript & { id: string }>,
  folders: ReadonlyArray<FolderLabelFolder>,
): Map<string, FolderLabel> {
  const byId = indexFolders(folders);
  return new Map(transcripts.map((transcript) => [transcript.id, labelWithIndex(transcript, byId)]));
}

/** צומת בעץ התיקיות שנבנה בפועל — תואם ל-FolderTreeNode. */
export interface FolderTreeLike {
  id: string;
  children: ReadonlyArray<FolderTreeLike>;
}

/**
 * חלוקת התמלולים לפי התיקייה שבה יוצגו בעץ; null הוא "ללא תיקייה".
 *
 * העץ נבנה מהשורש, ולכן תיקייה שאביה נמחק, או שנמצאת במעגל, קיימת ברשימת
 * התיקיות אבל לא מופיעה בעץ. תמלול בתיקייה כזאת היה נעלם מהחלון, ולכן הוא
 * מוצג עם התמלולים שאין להם תיקייה. סדר התמלולים בכל תיקייה נשמר כמו בקלט.
 */
export function transcriptsByTreeFolder<T extends { folder_id?: string | null }>(
  transcripts: ReadonlyArray<T>,
  tree: ReadonlyArray<FolderTreeLike>,
): Map<string | null, T[]> {
  const inTree = new Set<string>();
  const visit = (nodes: ReadonlyArray<FolderTreeLike>) => {
    for (const node of nodes) {
      // שמירה מפני עץ פגום שבו אותו צומת מופיע פעמיים
      if (inTree.has(node.id)) continue;
      inTree.add(node.id);
      visit(node.children);
    }
  };
  visit(tree);

  const byFolder = new Map<string | null, T[]>();
  for (const transcript of transcripts) {
    const key = transcript.folder_id && inTree.has(transcript.folder_id) ? transcript.folder_id : null;
    const list = byFolder.get(key);
    if (list) list.push(transcript);
    else byFolder.set(key, [transcript]);
  }
  return byFolder;
}
