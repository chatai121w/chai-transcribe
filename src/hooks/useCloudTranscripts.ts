import { useEffect, useCallback, useMemo, useSyncExternalStore } from 'react';
import { supabase } from '@/integrations/supabase/client';
import { useAuth } from '@/contexts/AuthContext';
import { toast } from '@/hooks/use-toast';
import { debugLog } from '@/lib/debugLogger';
import { isExpectedNavigationAbort } from '@/lib/navigationAbort';
import { db, isDbAvailable } from '@/lib/localDb';
import { isAudioStillUsed } from '@/lib/sharedAudio';
import { useRefreshAfterAbsence } from '@/hooks/useRefreshAfterAbsence';
import { toast as sonnerToast } from 'sonner';
import { DeferredDeleteQueue, UNDO_DELETE_MS, hideItems, restoreItems } from '@/lib/deferredDelete';
import { transcriptMetaTagsForNewRecording } from '@/lib/transcriptMeta';
import {
  getLocalTranscripts,
  saveTranscriptLocally,
  updateTranscriptLocally,
  deleteTranscriptLocally,
  reconcileDeletedTranscripts,
  storeCloudTranscripts,
  withPendingLocalEdits,
  type CloudTranscriptRow,
} from '@/lib/syncEngine';
import {
  CLOUD_PAGE_SIZE,
  appendOlderPage,
  firstPageWindowStart,
  keepOlderRowsOnReload,
  idsPendingWhenRequested,
  loadOlderCloudPages,
} from '@/lib/cloudTranscriptPages';

export interface CloudTranscript {
  id: string;
  user_id: string;
  text: string;
  engine: string;
  tags: string[];
  notes: string;
  title: string;
  folder: string;
  folder_id?: string | null;
  category: string;
  is_favorite: boolean;
  audio_file_path: string | null;
  /** Local-only audio blob (IndexedDB-sourced transcripts) */
  audio_blob?: Blob;
  local_only?: boolean;
  /** Word-level timings for audio-sync player */
  word_timings?: Array<{word: string; start: number; end: number; probability?: number}> | null;
  /** User-edited text (original kept in `text`) */
  edited_text?: string | null;
  created_at: string;
  updated_at: string;
}

// ─────────────────────────────────────────────────────────────────────────
// Singleton store — shared across every component that calls useCloudTranscripts.
// Prevents duplicate fetches, duplicate realtime subscriptions, and duplicate
// re-renders that previously caused the "multiple spinners / refreshes" issue.
// ─────────────────────────────────────────────────────────────────────────

type StoreState = {
  transcripts: CloudTranscript[];
  isLoading: boolean;
};

let state: StoreState = { transcripts: [], isLoading: false };

/** מעדכן את נתיב התיקייה בכל התמלולים ששייכים אליה: בענן, בעותק המקומי ובמה שמוצג. */
export async function setFolderPath(folderId: string, folder: string): Promise<void> {
  const updated_at = new Date().toISOString();
  const { error } = await supabase.from('transcripts').update({ folder, updated_at }).eq('folder_id', folderId);
  if (error) throw error;
  if (await isDbAvailable()) {
    // סימון "ממתין להעלאה" אינו משתנה: שינויים אחרים שעוד לא עלו חייבים לעלות
    await db.transcripts.filter((row) => row.folder_id === folderId).modify({ folder, updated_at });
  }
  setState({
    transcripts: state.transcripts.map((row) => (row.folder_id === folderId ? { ...row, folder, updated_at } : row)),
  });
}

const listeners = new Set<() => void>();

function setState(next: Partial<StoreState>) {
  state = { ...state, ...next };
  listeners.forEach(l => l());
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => { listeners.delete(l); };
}

function getSnapshot() {
  return state;
}

// Fetch dedup & cooldown
let activeUserId: string | null = null;
let inflightFetch: Promise<void> | null = null;
let lastFetchAt = 0;
const FETCH_COOLDOWN_MS = 4000;
// העמודים הישנים נטענים פעם אחת בכל כניסה לאתר (או ברענון ידני); טעינה חוזרת רגילה מביאה רק את העמוד הראשון
let olderPagesLoadedFor: string | null = null;
// טעינת העמודים הישנים ממשיכה ברקע אחרי שהטעינה הרגילה הסתיימה, ואסור ששתיים ירוצו במקביל
let olderPagesRunning: Promise<void> | null = null;
// של מי הטעינה שרצה: משתמש אחר שנכנס בינתיים מתחיל טעינה משלו ואינו נחסם בגללה
let olderPagesRunningFor: string | null = null;
// המזהים שעמודי הרקע הביאו מהענן בכניסה הזאת, ושל איזה משתמש. רק הם נשארים על המסך
// בטעינה חוזרת — לא רשומה ישנה שיש לה רק עותק במחשב (ראה keepOlderRowsOnReload)
let olderPageIds = new Set<string>();
let olderPageIdsOwner: string | null = null;
// מזהים שנמחקו בזמן טעינת הרקע, כדי שעמוד שיצא לדרך לפני המחיקה לא יחזיר אותם
const removedDuringOlderPages = new Set<string>();
const transcriptAudioUploads = new Map<string, Promise<string>>();

function transcriptsEqual(a: CloudTranscript[], b: CloudTranscript[]): boolean {
  if (a === b) return true;
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    if (a[i].id !== b[i].id || a[i].updated_at !== b[i].updated_at) return false;
  }
  return true;
}

// ─── מחיקה עם ביטול (ראה deferredDelete) ───

/** התמלולים שהוסתרו וממתינים למחיקה, כדי שהמחיקה האמיתית תדע מה היה בהם (שמע, מקומי בלבד) */
const pendingDeleteSnapshots = new Map<string, CloudTranscript>();

function safeLocalStorage() {
  try { return typeof localStorage === 'undefined' ? null : localStorage; } catch { return null; }
}

/** המחיקה האמיתית של תמלול אחד: בענן, במחשב, וההקלטה אם אף תמלול אחר לא משתמש בה. */
async function deleteTranscriptForReal(id: string, known?: CloudTranscript): Promise<void> {
  let existing: CloudTranscript | undefined = known ?? state.transcripts.find((t) => t.id === id);
  if (!existing && await isDbAvailable()) {
    existing = (await db.transcripts.get(id)) as unknown as CloudTranscript | undefined;
  }
  if (existing?.local_only) {
    if (await isDbAvailable()) await db.transcripts.delete(id);
    setState({ transcripts: state.transcripts.filter((transcript) => transcript.id !== id) });
    return;
  }

  removedDuringOlderPages.add(id);
  olderPageIds.delete(id);
  // סימון "נמחק" במחשב: אם הענן לא זמין עכשיו, הסנכרון ישלים את המחיקה אחר כך
  await deleteTranscriptLocally(id);
  setState({ transcripts: state.transcripts.filter(t => t.id !== id) });

  let audioPath = existing?.audio_file_path ?? null;
  if (!existing) {
    const { data } = await supabase.from('transcripts').select('audio_file_path').eq('id', id).maybeSingle();
    audioPath = data?.audio_file_path ?? null;
  }

  const { error } = await supabase
    .from('transcripts')
    .delete()
    .eq('id', id);

  if (!error && await isDbAvailable()) {
    await db.transcripts.delete(id);
  }
  if (error) throw error;

  // ההקלטה נמחקת רק אחרי שהתמלול נמחק, ורק אם שום תמלול אחר אינו משתמש בה: עותק של
  // תמלול מחובר לאותו קובץ שמע, ומחיקת העותק מחקה גם את ההקלטה של המקור.
  if (audioPath && !(await isAudioStillUsed(audioPath))) {
    await supabase.storage.from('permanent-audio').remove([audioPath]);
  }
}

async function commitTranscriptDeletes(ids: string[]): Promise<void> {
  let failed = 0;
  for (const id of ids) {
    const snapshot = pendingDeleteSnapshots.get(id);
    pendingDeleteSnapshots.delete(id);
    try {
      await deleteTranscriptForReal(id, snapshot);
    } catch (error) {
      failed++;
      debugLog.error('Cloud', 'Error deleting transcript', error instanceof Error ? error.message : String(error));
    }
  }
  if (failed > 0) {
    toast({
      title: 'המחיקה מהענן לא הושלמה',
      description: 'השיעור סומן למחיקה במחשב, והמחיקה תושלם כשהחיבור לענן יחזור',
      variant: 'destructive',
    });
  }
}

const deleteQueue = new DeferredDeleteQueue({
  delayMs: UNDO_DELETE_MS,
  storage: safeLocalStorage(),
  commit: commitTranscriptDeletes,
  announce: ({ count, undo }) => {
    sonnerToast(count === 1 ? 'השיעור נמחק' : `${count} שיעורים נמחקו`, {
      duration: UNDO_DELETE_MS,
      action: {
        label: 'בטל',
        onClick: () => {
          if (undo()) sonnerToast('השיעור הוחזר', { duration: 2500 });
        },
      },
    });
  },
});

/** תמלולים שממתינים למחיקה לא מוצגים, גם כשהם מגיעים שוב מהענן או מהמחשב */
function withoutPendingDeletes<T extends { id: string }>(rows: T[]): T[] {
  return rows.some((row) => deleteQueue.isPending(row.id)) ? rows.filter((row) => !deleteQueue.isPending(row.id)) : rows;
}

let resumedDeletesFor: string | null = null;

/** מסתיר מיד ומתזמן מחיקה אמיתית עם אפשרות ביטול */
function requestDeferredDelete(userId: string, ids: string[]) {
  const fresh = ids.filter((id) => id && !deleteQueue.isPending(id));
  if (fresh.length === 0) return;
  const hidden = hideItems(state.transcripts, fresh);
  hidden.removed.forEach(({ item }) => pendingDeleteSnapshots.set(item.id, item));
  setState({ transcripts: hidden.list });
  deleteQueue.request(userId, fresh, () => {
    // אם הגיע עדכון מהענן בזמן ההמתנה, חוזרת הגרסה המעודכנת — באותו מקום
    const latest = hidden.removed.map((removed) => ({ ...removed, item: pendingDeleteSnapshots.get(removed.item.id) ?? removed.item }));
    latest.forEach(({ item }) => pendingDeleteSnapshots.delete(item.id));
    setState({ transcripts: restoreItems(state.transcripts, latest) });
  });
}

// ─── טעינת הרשימה מהענן בעמודים — ההחלטות עצמן ב-cloudTranscriptPages ───

async function fetchCloudPage(cursor: string | null): Promise<CloudTranscript[]> {
  let query = supabase.from('transcripts').select('*');
  if (cursor) query = query.lte('created_at', cursor);
  // מיון משני לפי מזהה: סדר קבוע בין רשומות עם אותו זמן יצירה, כדי שהעמודים יתחברו
  const { data, error } = await query
    .order('created_at', { ascending: false })
    .order('id', { ascending: false })
    .limit(CLOUD_PAGE_SIZE);
  if (error) throw error;
  return (data as CloudTranscript[]) || [];
}

/*
  האם עדיין מותר לגעת ברשימה בשביל הטעינה של userId.
  בודקים את החיבור עצמו ולא משתנה פנימי: אחרי התנתקות הבקשה הבאה יוצאת כאורח
  ומקבלת רשימה ריקה, ואחרי החלפת משתמש היא מביאה רשומות של מישהו אחר. בנוסף,
  אם אין יותר רכיב שמשתמש ברשימה, אין בשביל מי להמשיך.
*/
async function olderPagesStillWanted(userId: string): Promise<boolean> {
  if (mountedCount <= 0) return false;
  const { data } = await supabase.auth.getSession();
  return data.session?.user?.id === userId;
}

/*
  העמודים הישנים, ברקע. הם רק מוסיפים — למסך ולמחשב — ולעולם לא מוחקים: אין
  כאן בדיקת "נמחק בענן" ואין סינון של המסך. הבדיקה הזאת נעשית רק אחרי העמוד
  הראשון, כמו קודם, ולכן טעינה ארוכה לא פותחת שום חלון לאבדן נתונים.
*/
async function loadOlderPagesInBackground(userId: string, firstPage: CloudTranscript[]) {
  const result = await loadOlderCloudPages({
    firstPage,
    fetchPage: fetchCloudPage,
    stillWanted: () => olderPagesStillWanted(userId),
    addPage: async (page) => {
      // עמוד של משתמש אחר (או אחרי שהתחילה טעינה חדשה) אינו נרשם ואינו מוצג
      if (olderPageIdsOwner !== userId) return;
      const kept = page.filter(row => !removedDuringOlderPages.has(row.id) && !deleteQueue.isPending(row.id));
      kept.forEach(row => olderPageIds.add(row.id));
      // ממזגים אל הרשימה כפי שהיא עכשיו, כדי לא לדרוס עדכון חי או שמירה שקרו בינתיים
      const next = appendOlderPage(state.transcripts, kept, removedDuringOlderPages);
      if (next !== state.transcripts) setState({ transcripts: next });
      // שומר על השמע המקומי ועל עריכות שממתינות להעלאה — ראה storeCloudTranscripts
      await storeCloudTranscripts(kept as unknown as CloudTranscriptRow[]);
    },
  });
  if (result.reason === 'failed') {
    const err = result.error;
    if (!isExpectedNavigationAbort(err)) {
      debugLog.error('Cloud', 'Error fetching older transcript page', err instanceof Error ? err.message : String(err));
    }
  } else {
    debugLog.info('Cloud', `Older transcript pages: ${result.pagesLoaded} pages (${result.reason})`);
  }
}

async function doFetch(userId: string, force = false) {
  const now = Date.now();
  if (!force && now - lastFetchAt < FETCH_COOLDOWN_MS) return;
  if (inflightFetch) return inflightFetch;

  lastFetchAt = now;
  const wantOlderPages = force || olderPagesLoadedFor !== userId;
  // סימון הטעינה מחליף את כל הרשימה בסמל המתנה, ולכן רק כשאין מה להציג או כשביקשו רענון במפורש
  setState({ isLoading: force || state.transcripts.length === 0 });

  inflightFetch = (async () => {
    try {
      // 1) Local DB first (instant)
      const local = await getLocalTranscripts(userId);
      const localVisible = withoutPendingDeletes(local as CloudTranscript[]);
      if (localVisible.length > 0 && !transcriptsEqual(state.transcripts, localVisible)) {
        setState({ transcripts: localVisible });
        debugLog.info('Cloud', `Loaded ${local.length} transcripts from local DB`);
      }

      // 2) Cloud — העמוד הראשון (החדשים ביותר), בדיוק כמו קודם
      const cloud = await fetchCloudPage(null);
      // עמוד מלא אינו כל הרשימה: תמלול ישן ממנו לא נמחק, הוא רק מחוץ לחלון
      const cloudWindowStart = firstPageWindowStart(cloud);
      const alreadyRunning = olderPagesRunning !== null && olderPagesRunningFor === userId;
      const startOlderPages = cloudWindowStart !== null && wantOlderPages && !alreadyRunning;

      const localOnly = local
        .filter((transcript) => transcript.local_only)
        .map((transcript) => transcript as CloudTranscript);
      const firstPageList = [...localOnly, ...withPendingLocalEdits(cloud, local)]
        .sort((a, b) => b.created_at.localeCompare(a.created_at));
      // טעינה חוזרת של העמוד הראשון בלבד: מה שעמודים ישנים כבר הוסיפו למסך נשאר
      const visibleTranscripts = withoutPendingDeletes(startOlderPages
        ? firstPageList
        : keepOlderRowsOnReload(firstPageList, state.transcripts, cloudWindowStart,
            olderPageIdsOwner === userId ? olderPageIds : new Set<string>()));
      if (!transcriptsEqual(state.transcripts, visibleTranscripts)) {
        setState({ transcripts: visibleTranscripts });
      }

      // 3) Mirror cloud → local DB
      if (await isDbAvailable()) {
        const cloudIds = new Set(cloud.map(t => t.id));
        // מה שהמתין להעלאה כשהבקשה יצאה אינו נמחק בטעינה הזאת — ראה idsPendingWhenRequested
        idsPendingWhenRequested(local).forEach(id => cloudIds.add(id));
        // שומר על השמע המקומי ועל עריכות שממתינות להעלאה — ראה storeCloudTranscripts
        await storeCloudTranscripts(cloud as unknown as CloudTranscriptRow[]);
        await reconcileDeletedTranscripts(userId, cloudIds, cloudWindowStart);
        debugLog.info('Cloud', `Synced ${cloud.length} transcripts to local DB`);
      }

      // 4) רק כשהעמוד הראשון מלא: העמודים הישנים ברקע. סימן הטעינה לא מחכה להם
      if (startOlderPages) {
        olderPagesLoadedFor = userId;
        olderPageIds = new Set<string>();
        olderPageIdsOwner = userId;
        removedDuringOlderPages.clear();
        const running = loadOlderPagesInBackground(userId, cloud);
        olderPagesRunning = running;
        olderPagesRunningFor = userId;
        void running.finally(() => {
          if (olderPagesRunning === running) {
            olderPagesRunning = null;
            olderPagesRunningFor = null;
          }
        });
      }
    } catch (err) {
      // A document reload cancels its outstanding fetches. This is expected and
      // must not be reported as a cloud failure in diagnostics or acceptance QA.
      if (!isExpectedNavigationAbort(err)) {
        debugLog.error('Cloud', 'Error fetching transcripts', err instanceof Error ? err.message : String(err));
      }
    } finally {
      setState({ isLoading: false });
      inflightFetch = null;
    }
  })();

  return inflightFetch;
}

// Single realtime channel for the active user
let realtimeChannel: ReturnType<typeof supabase.channel> | null = null;

function startRealtime(userId: string) {
  if (realtimeChannel && activeUserId === userId) return;
  stopRealtime();
  activeUserId = userId;

  realtimeChannel = supabase
    .channel(`transcripts-changes-${userId}`)
    .on('postgres_changes',
      { event: 'INSERT', schema: 'public', table: 'transcripts' },
      async (payload) => {
        const newItem = payload.new as CloudTranscript;
        if (deleteQueue.isPending(newItem.id)) return;
        if (state.transcripts.some(t => t.id === newItem.id)) return;
        setState({ transcripts: [newItem, ...state.transcripts] });
        await storeCloudTranscripts([newItem as unknown as CloudTranscriptRow]);
      })
    .on('postgres_changes',
      { event: 'UPDATE', schema: 'public', table: 'transcripts' },
      async (payload) => {
        const updated = payload.new as CloudTranscript;
        if (deleteQueue.isPending(updated.id)) {
          // אם המחיקה תבוטל, יחזור העדכון האחרון
          pendingDeleteSnapshots.set(updated.id, updated);
          return;
        }
        const cur = state.transcripts.find(t => t.id === updated.id);
        if (cur && cur.updated_at === updated.updated_at) return;
        setState({ transcripts: state.transcripts.map(t => t.id === updated.id ? updated : t) });
        await storeCloudTranscripts([updated as unknown as CloudTranscriptRow]);
      })
    .on('postgres_changes',
      { event: 'DELETE', schema: 'public', table: 'transcripts' },
      async (payload) => {
        removedDuringOlderPages.add((payload.old as any).id);
        olderPageIds.delete((payload.old as any).id);
        setState({ transcripts: state.transcripts.filter(t => t.id !== (payload.old as any).id) });
        if (await isDbAvailable()) {
          await db.transcripts.delete((payload.old as any).id);
        }
      })
    .subscribe();
}

function stopRealtime() {
  if (realtimeChannel) {
    supabase.removeChannel(realtimeChannel);
    realtimeChannel = null;
  }
  activeUserId = null;
}

// Track how many React consumers are mounted — tear down realtime only when none remain.
let mountedCount = 0;

export const useCloudTranscripts = () => {
  const { user, isAuthenticated } = useAuth();
  const snap = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);

  // Mount/unmount tracking + bootstrap fetch + realtime
  useEffect(() => {
    if (!isAuthenticated || !user) return;
    mountedCount++;
    if (resumedDeletesFor !== user.id) {
      // מחיקות שנשארו פתוחות כשהדף נסגר בפעם הקודמת — מושלמות עכשיו
      resumedDeletesFor = user.id;
      deleteQueue.resumeStored(user.id);
    }
    doFetch(user.id);
    startRealtime(user.id);
    return () => {
      mountedCount--;
      if (mountedCount <= 0) {
        mountedCount = 0;
        stopRealtime();
      }
    };
  }, [isAuthenticated, user]);

  useRefreshAfterAbsence(() => { if (isAuthenticated && user) void doFetch(user.id); });

  const fetchTranscripts = useCallback(async () => {
    if (!user) return;
    await doFetch(user.id, true);
  }, [user]);

  const uploadAudioFile = useCallback(async (file: File): Promise<string | null> => {
    if (!user) return null;
    try {
      const ext = file.name.split('.').pop() || 'wav';
      const filePath = `${user.id}/${Date.now()}_${file.name.replace(/[^a-zA-Z0-9._-]/g, '_')}.${ext}`;
      const { error } = await supabase.storage
        .from('permanent-audio')
        .upload(filePath, file, { cacheControl: '3600', upsert: false });
      if (error) throw error;
      return filePath;
    } catch (error) {
      debugLog.error('Cloud', 'Error uploading audio', error instanceof Error ? error.message : String(error));
      return null;
    }
  }, [user]);

  const getAudioUrl = useCallback(async (filePath: string): Promise<string | null> => {
    try {
      const { data, error } = await supabase.storage
        .from('permanent-audio')
        .createSignedUrl(filePath, 3600);
      if (error) throw error;
      return data.signedUrl;
    } catch (error) {
      debugLog.error('Cloud', 'Error getting audio URL', error instanceof Error ? error.message : String(error));
      return null;
    }
  }, []);

  const deleteAudioFile = useCallback(async (filePath: string): Promise<boolean> => {
    const { error } = await supabase.storage.from('permanent-audio').remove([filePath]);
    if (error) {
      debugLog.error('Cloud', 'Error deleting recovery audio', error.message);
      return false;
    }
    return true;
  }, []);

  const ensureTranscriptAudioUploaded = useCallback(async (id: string): Promise<string | null> => {
    const activeUpload = transcriptAudioUploads.get(id);
    if (activeUpload) return activeUpload;

    const cloudTranscript = state.transcripts.find((transcript) => transcript.id === id);
    if (cloudTranscript?.audio_file_path) return cloudTranscript.audio_file_path;

    if (!user) return null;
    const { data: remoteTranscript, error: remoteError } = await supabase
      .from('transcripts')
      .select('audio_file_path')
      .eq('id', id)
      .maybeSingle();
    if (remoteError) throw remoteError;
    if (remoteTranscript?.audio_file_path) {
      const audioPath = remoteTranscript.audio_file_path;
      if (await isDbAvailable()) {
        await db.transcripts.update(id, { audio_file_path: audioPath, _dirty: false });
      }
      setState({
        transcripts: state.transcripts.map((transcript) =>
          transcript.id === id ? { ...transcript, audio_file_path: audioPath } : transcript,
        ),
      });
      return audioPath;
    }

    if (!(await isDbAvailable())) return null;

    const localTranscript = await db.transcripts.get(id);
    if (!localTranscript?.audio_blob) return null;

    const blob = localTranscript.audio_blob;
    const extension = blob.type?.split('/')[1]?.split(';')[0] || 'wav';
    const audioFile = blob instanceof File
      ? blob
      : new File([blob], `${localTranscript.title || `audio-${id}`}.${extension}`, {
          type: blob.type || 'audio/wav',
        });
    const uploadPromise = (async () => {
      const audioPath = await uploadAudioFile(audioFile);
      if (!audioPath) throw new Error('העלאת קובץ האודיו לענן נכשלה');

      const updatedAt = new Date().toISOString();
      const { error } = await supabase
        .from('transcripts')
        .update({ audio_file_path: audioPath, updated_at: updatedAt })
        .eq('id', id);
      if (error) throw error;

      await db.transcripts.update(id, {
        audio_file_path: audioPath,
        updated_at: updatedAt,
        _dirty: false,
      });
      setState({
        transcripts: state.transcripts.map((transcript) =>
          transcript.id === id
            ? { ...transcript, audio_file_path: audioPath, updated_at: updatedAt }
            : transcript,
        ),
      });
      debugLog.info('Cloud', `Audio upload complete before dependent action: ${audioPath}`);
      return audioPath;
    })();
    transcriptAudioUploads.set(id, uploadPromise);
    try {
      return await uploadPromise;
    } finally {
      if (transcriptAudioUploads.get(id) === uploadPromise) transcriptAudioUploads.delete(id);
    }
  }, [user, uploadAudioFile]);

  const saveTranscript = useCallback(async (
    text: string,
    engine: string,
    title?: string,
    audioFile?: File,
    wordTimings?: Array<{word: string; start: number; end: number; probability?: number}> | null,
    folder?: string,
    options?: { waitForAudioUpload?: boolean },
  ): Promise<CloudTranscript | null> => {
    if (!user) {
      const history = JSON.parse(localStorage.getItem('transcript_history') || '[]');
      const entry = { text, timestamp: Date.now(), engine, tags: [], notes: '', word_timings: wordTimings || null, folder: folder || '' };
      const updated = [entry, ...history].slice(0, 50);
      localStorage.setItem('transcript_history', JSON.stringify(updated));
      return null;
    }

    try {
      const autoTitle = title || text.substring(0, 60).replace(/\n/g, ' ') + '...';
      // חתימת ההקלטה (לזיהוי הקלטה שכבר תומללה) ומסכת ודף משם הקובץ — בתוך התגיות
      const metaTags = await transcriptMetaTagsForNewRecording(audioFile, title);
      const now = new Date().toISOString();
      const localId = crypto.randomUUID();
      const localRecord = {
        id: localId,
        user_id: user.id,
        text,
        engine,
        title: autoTitle,
        tags: metaTags,
        notes: '',
        folder: folder || '',
        category: '',
        is_favorite: false,
        audio_file_path: null as string | null,
        word_timings: wordTimings || null,
        edited_text: null as string | null,
        created_at: now,
        updated_at: now,
        audio_blob: audioFile || undefined,
      };

      await saveTranscriptLocally(localRecord);

      const { data, error } = await supabase
        .from('transcripts')
        .insert({
          user_id: user.id,
          text,
          engine,
          title: autoTitle,
          tags: metaTags,
          notes: '',
          folder: folder || '',
          word_timings: wordTimings || null,
        })
        .select()
        .single();

      if (error) throw error;

      if (data) {
        await db.transcripts.delete(localId);
        await saveTranscriptLocally({
          ...data as CloudTranscript,
          tags: data.tags || [], notes: data.notes || '',
          title: data.title || '', folder: data.folder || '',
          category: data.category || '', is_favorite: data.is_favorite || false,
          audio_blob: audioFile || undefined,
        });
        await db.transcripts.update(data.id, { _dirty: false });

        // Optimistic insert into the store (realtime will dedupe)
        if (!state.transcripts.some(t => t.id === data.id)) {
          setState({ transcripts: [data as CloudTranscript, ...state.transcripts] });
        }
      }

      if (audioFile && data) {
        const cloudId = data.id;
        const persistAudio = async () => {
          const audioPath = await uploadAudioFile(audioFile);
          if (!audioPath) throw new Error('העלאת קובץ האודיו לענן נכשלה');
          const { error: audioUpdateError } = await supabase
            .from('transcripts')
            .update({ audio_file_path: audioPath, updated_at: new Date().toISOString() })
            .eq('id', cloudId);
          if (audioUpdateError) throw audioUpdateError;

          if (await isDbAvailable()) {
            await db.transcripts.update(cloudId, { audio_file_path: audioPath });
          }
          setState({
            transcripts: state.transcripts.map((transcript) =>
              transcript.id === cloudId
                ? { ...transcript, audio_file_path: audioPath }
                : transcript,
            ),
          });
          debugLog.info('Cloud', `Audio upload complete: ${audioPath}`);
          return audioPath;
        };

        const startAudioUpload = () => {
          const activeUpload = transcriptAudioUploads.get(cloudId);
          if (activeUpload) return activeUpload;
          const uploadPromise = persistAudio();
          transcriptAudioUploads.set(cloudId, uploadPromise);
          void uploadPromise.finally(() => {
            if (transcriptAudioUploads.get(cloudId) === uploadPromise) transcriptAudioUploads.delete(cloudId);
          }).catch(() => undefined);
          return uploadPromise;
        };

        if (options?.waitForAudioUpload) {
          const audioPath = await startAudioUpload();
          (data as CloudTranscript).audio_file_path = audioPath;
        } else {
          void startAudioUpload().catch((err) => {
            debugLog.error('Cloud', 'Background audio upload failed', err instanceof Error ? err.message : String(err));
          });
        }
      }

      return data as CloudTranscript;
    } catch (error) {
      debugLog.error('Cloud', 'Error saving transcript', error instanceof Error ? error.message : String(error));
      toast({
        title: 'שגיאה בשמירה',
        description: 'לא ניתן לשמור את התמלול בענן',
        variant: 'destructive',
      });
      return null;
    }
  }, [user, uploadAudioFile]);

  const saveLocalTranscript = useCallback(async ({
    text = '',
    engine = 'audio-cut-local',
    title,
    audioFile,
    folder = '',
    folderId = null,
  }: {
    text?: string;
    engine?: string;
    title: string;
    audioFile: File;
    folder?: string;
    folderId?: string | null;
  }): Promise<CloudTranscript | null> => {
    if (!user || !(await isDbAvailable())) return null;

    const now = new Date().toISOString();
    const transcript: CloudTranscript = {
      id: crypto.randomUUID(),
      user_id: user.id,
      text,
      engine,
      title,
      tags: [],
      notes: '',
      folder,
      folder_id: folderId,
      category: '',
      is_favorite: false,
      audio_file_path: null,
      created_at: now,
      updated_at: now,
      local_only: true,
    };
    await db.transcripts.put({
      ...transcript,
      audio_blob: audioFile,
      _dirty: false,
      _deleted: false,
    });
    // Keep the in-memory record usable immediately by folder pickers and
    // players. Previously the blob existed only in IndexedDB until refresh,
    // so newly cut local audio was incorrectly filtered out of the picker.
    setState({ transcripts: [{ ...transcript, audio_blob: audioFile } as CloudTranscript, ...state.transcripts] });
    return transcript;
  }, [user]);

  const updateTranscript = useCallback(async (
    id: string,
    updates: Partial<Pick<CloudTranscript, 'text' | 'tags' | 'notes' | 'title' | 'folder' | 'folder_id' | 'category' | 'is_favorite' | 'edited_text' | 'word_timings' | 'audio_file_path'>>
  ) => {
    try {
      const existing = state.transcripts.find((transcript) => transcript.id === id);
      if (existing?.local_only) {
        const updatedAt = new Date().toISOString();
        await db.transcripts.update(id, {
          ...updates,
          updated_at: updatedAt,
          _dirty: false,
        });
        setState({
          transcripts: state.transcripts.map((transcript) =>
            transcript.id === id
              ? { ...transcript, ...updates, updated_at: updatedAt }
              : transcript,
          ),
        });
        return true;
      }

      await updateTranscriptLocally(id, updates);

      // Optimistic update in store
      setState({
        transcripts: state.transcripts.map(t =>
          t.id === id ? { ...t, ...updates, updated_at: new Date().toISOString() } as CloudTranscript : t
        ),
      });

      const { error } = await supabase
        .from('transcripts')
        .update({ ...updates, updated_at: new Date().toISOString() })
        .eq('id', id);

      if (!error) {
        await db.transcripts.update(id, { _dirty: false });
      }
      if (error) throw error;
      return true;
    } catch (error) {
      debugLog.error('Cloud', 'Error updating transcript (saved locally)', error instanceof Error ? error.message : String(error));
      return false;
    }
  }, []);

  /**
   * מחיקה עם ביטול: התמלול נעלם מיד, מופיעה הודעה עם "בטל", והמחיקה האמיתית (ענן ומחשב)
   * נעשית רק אחרי שהזמן עובר. כמה מחיקות באותו רגע (בחירה מרובה) הן קבוצה אחת.
   */
  const deleteTranscript = useCallback(async (id: string) => {
    if (!user) {
      await deleteTranscriptForReal(id).catch((error) => {
        debugLog.error('Cloud', 'Error deleting transcript', error instanceof Error ? error.message : String(error));
      });
      return;
    }
    requestDeferredDelete(user.id, [id]);
  }, [user]);

  const deleteTranscripts = useCallback(async (ids: string[]) => {
    if (!user) return;
    requestDeferredDelete(user.id, ids);
  }, [user]);

  /**
   * מחיקה מיידית בלי ביטול — רק לפעולות פנימיות שבהן התמלול כבר הוחלף בעותק אחר
   * (החלפה בשם זהה, העברה לכונן הענן). לא ללחיצה של המשתמש על "מחק".
   */
  const deleteTranscriptNow = useCallback(async (id: string) => {
    try {
      await deleteTranscriptForReal(id);
    } catch (error) {
      debugLog.error('Cloud', 'Error deleting transcript', error instanceof Error ? error.message : String(error));
      toast({
        title: 'שגיאה במחיקה',
        description: 'לא ניתן למחוק את התמלול',
        variant: 'destructive',
      });
    }
  }, []);

  /** "נקה הכל": כמו מחיקה מרובה של כל מה שמוצג, עם אותה אפשרות ביטול */
  const deleteAll = useCallback(async () => {
    if (!user) return;
    requestDeferredDelete(user.id, state.transcripts.map((t) => t.id));
  }, [user]);

  const stats = useMemo(() => ({
    total: snap.transcripts.length,
    engines: [...new Set(snap.transcripts.map(t => t.engine))],
    totalChars: snap.transcripts.reduce((sum, t) => sum + (t.text?.length ?? 0), 0),
  }), [snap.transcripts]);

  return {
    transcripts: snap.transcripts,
    isLoading: snap.isLoading,
    saveTranscript,
    saveLocalTranscript,
    updateTranscript,
    deleteTranscript,
    deleteTranscripts,
    deleteTranscriptNow,
    deleteAll,
    fetchTranscripts,
    getAudioUrl,
    uploadAudioFile,
    deleteAudioFile,
    ensureTranscriptAudioUploaded,
    stats,
    isCloud: isAuthenticated,
  };
};
