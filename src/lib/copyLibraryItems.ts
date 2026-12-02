/**
 * העתקת תמלולים ותיקיות במנהל הקבצים.
 *
 * קודם העתקת תיקייה לא עשתה דבר אבל הוצג "הודבק בהצלחה", והעתקת תמלול לא בדקה אם הענן
 * קיבל את העותק. בנוסף, העותק קיבל את התמלול המקורי בלי העריכה, בלי התזמונים ובלי השמע.
 * כאן הנתונים נקראים מהענן ולא מהרשימה שעל המסך (היא לא תמיד מלאה), וכל כישלון נזרק.
 */
import { supabase } from '@/integrations/supabase/client';
import type { FolderNode } from '@/hooks/useFolderTree';

const PAGE = 1000;

type CreateFolder = (input: Partial<FolderNode> & { name: string }) => Promise<FolderNode | null | undefined | void>;

/** עותק מלא של תמלול, כולל העריכה, התזמונים והחיבור להקלטה. */
export async function copyTranscript(id: string, folderId: string | null, folder: string, title?: (original: string) => string): Promise<void> {
  const { data, error } = await supabase
    .from('transcripts')
    .select('user_id, text, edited_text, engine, tags, notes, title, folder, category, audio_file_path, word_timings')
    .eq('id', id)
    .maybeSingle();
  if (error) throw error;
  if (!data) throw new Error('התמלול לא נמצא בענן');
  const row = data as Record<string, unknown>;
  const name = (row.title as string) || 'תמלול';
  const { error: insertError } = await supabase
    .from('transcripts')
    .insert({ ...row, title: title ? title(name) : name, folder_id: folderId, folder } as never);
  if (insertError) throw insertError;
}

async function transcriptIdsInFolder(folderId: string): Promise<string[]> {
  const ids: string[] = [];
  for (let from = 0; ; from += PAGE) {
    const { data, error } = await supabase
      .from('transcripts')
      .select('id')
      .eq('folder_id' as never, folderId as never)
      .order('id')
      .range(from, from + PAGE - 1);
    if (error) throw error;
    const rows = (data || []) as unknown as Array<{ id: string }>;
    ids.push(...rows.map((row) => row.id));
    if (rows.length < PAGE) return ids;
  }
}

/**
 * עותק של תיקייה עם כל מה שבתוכה. התיקיות לעותק נלקחות מרשימה שצולמה לפני שהתחלנו,
 * ולכן גם הדבקה של תיקייה לתוך עצמה אינה נכנסת ללולאה.
 */
export async function copyFolder(
  folder: FolderNode,
  parentId: string | null,
  allFolders: ReadonlyArray<FolderNode>,
  createFolder: CreateFolder,
  parentPath: string,
  isTop = true,
): Promise<void> {
  // גם התמלולים נקראים לפני היצירה, מאותה סיבה
  const transcriptIds = await transcriptIdsInFolder(folder.id);
  const children = allFolders.filter((candidate) => candidate.parent_id === folder.id);
  const name = isTop ? `${folder.name} (עותק)` : folder.name;
  const path = parentPath ? `${parentPath} / ${name}` : name;
  const created = await createFolder({
    name,
    parent_id: parentId,
    color: folder.color,
    emoji: folder.emoji,
    position: folder.position,
  });
  if (!created) throw new Error('יצירת התיקייה נכשלה');
  for (const id of transcriptIds) await copyTranscript(id, created.id, path);
  for (const child of children) await copyFolder(child, created.id, allFolders, createFolder, path, false);
}
