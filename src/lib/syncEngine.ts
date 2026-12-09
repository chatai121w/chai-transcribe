import { db, isDbAvailable, type LocalTranscript, type LocalPreferences, type LocalApiKeys } from './localDb';
import { supabase } from '@/integrations/supabase/client';
import { debugLog } from './debugLogger';

// ─── Sync Engine ─────────────────────────────────────────────────
// Responsible for keeping local IndexedDB ↔ Supabase cloud in sync.
// Strategy: local-first reads, write-through to cloud, periodic pull.

const SYNC_COOLDOWN_MS = 30_000; // minimum 30s between full syncs
// Persist lastSyncTime in sessionStorage so HMR module re-evaluations in dev
// don't reset it to 0 and trigger an immediate sync on every file save.
const SYNC_TS_KEY = '__sync_last_at__';
function getLastSyncTime(): number { return Number(sessionStorage.getItem(SYNC_TS_KEY) || 0); }
function setLastSyncTime(t: number): void { sessionStorage.setItem(SYNC_TS_KEY, String(t)); }
let syncInFlight: Promise<void> | null = null;

/** Full sync: pull cloud → local, push dirty local → cloud */
export async function syncAll(userId: string): Promise<void> {
  // Cooldown and inflight checks are synchronous (no await before them) to
  // prevent the race where multiple concurrent callers all pass before any
  // one of them sets lastSyncTime.
  const now = Date.now();
  if (now - getLastSyncTime() < SYNC_COOLDOWN_MS) return;
  if (syncInFlight) return;
  setLastSyncTime(now);

  if (!(await isDbAvailable())) return;

  debugLog.info('Sync', 'Starting full sync...');
  syncInFlight = (async () => {
    try {
      await Promise.all([
        syncTranscriptsDown(userId),
        syncPreferencesDown(userId),
        syncApiKeysDown(userId),
      ]);
      await Promise.all([
        pushDirtyTranscripts(userId),
        pushDirtyPreferences(userId),
        pushDirtyApiKeys(userId),
      ]);
      debugLog.info('Sync', 'Full sync complete');
    } catch (err) {
      debugLog.error('Sync', 'Sync failed', err instanceof Error ? err.message : String(err));
    } finally {
      syncInFlight = null;
    }
  })();
  return syncInFlight;
}

// ─── Transcripts ─────────────────────────────────────────────────

/*
  כתיבה של רשומות מהענן לעותק המקומי — מקום אחד לכל המסלולים (טעינת הרשימה,
  המשיכה התקופתית, ועדכון בזמן אמת).

  מסד הנתונים של הדפדפן מחליף רשומה שלמה בכל כתיבה. הענן אינו מכיר את מה שקיים
  רק במחשב, ולכן כתיבה של רשומת הענן כמו שהיא מחקה בכל טעינה את השמע ששמור
  במחשב; המשיכה התקופתית, שבנתה רשומה מרשימת שדות קבועה, מחקה גם את שיוך
  התיקייה. כאן שומרים את השמע המקומי, לא נוגעים ברשומה שממתינה להעלאה, ולא
  כותבים מחדש רשומה שלא השתנתה (כתיבה חוזרת של רשומה עם שמע מעתיקה את כל השמע).
*/
export type CloudTranscriptRow = { id: string; updated_at?: string | null } & Record<string, unknown>;

/** רשומה מהענן, מוכנה לשמירה במחשב, בלי לאבד את השמע ששמור רק בו. */
export function cloudRowForLocal(row: CloudTranscriptRow, existing?: LocalTranscript | null): LocalTranscript {
  const record = {
    ...row,
    tags: (row.tags as string[] | null) || [],
    notes: (row.notes as string | null) || '',
    title: (row.title as string | null) || '',
    folder: (row.folder as string | null) || '',
    category: (row.category as string | null) || '',
    is_favorite: Boolean(row.is_favorite),
    _dirty: false,
    _deleted: false,
  } as unknown as LocalTranscript;
  if (existing?.audio_blob) record.audio_blob = existing.audio_blob;
  return record;
}

/** האם העותק המקומי כבר זהה לענן, כך שאין מה לכתוב. */
export function localCopyIsCurrent(row: CloudTranscriptRow, existing?: LocalTranscript | null): boolean {
  if (!existing || existing._deleted || !row.updated_at) return false;
  return existing.updated_at === row.updated_at
    && (existing.folder_id ?? null) === ((row.folder_id as string | null | undefined) ?? null)
    && (existing.audio_file_path ?? null) === ((row.audio_file_path as string | null | undefined) ?? null);
}

/** האם הגרסה שבענן חדשה מהגרסה המקומית. */
export function cloudIsNewer(cloudUpdatedAt?: string | null, localUpdatedAt?: string | null): boolean {
  if (!cloudUpdatedAt) return false;
  if (!localUpdatedAt) return true;
  return new Date(cloudUpdatedAt).getTime() > new Date(localUpdatedAt).getTime();
}

/**
 * הרשימה שמוצגת למשתמש: מה שבענן, ומעליו עריכות מקומיות שעוד לא עלו.
 * בלי זה, עריכה שנעשתה בלי חיבור לרשת נעלמת מהמסך ברגע שהרשימה נטענת מהענן,
 * עד שההעלאה ברקע מסתיימת.
 */
export function withPendingLocalEdits<T extends { id: string; updated_at?: string | null }>(cloud: T[], local: LocalTranscript[]): T[] {
  const pending = local.filter(t => t._dirty === true && !t._deleted && !t.local_only);
  if (pending.length === 0) return cloud;
  const pendingById = new Map(pending.map(t => [t.id, t]));
  const cloudIds = new Set(cloud.map(row => row.id));
  const merged = cloud.map(row => {
    const edit = pendingById.get(row.id);
    if (!edit || cloudIsNewer(row.updated_at, edit.updated_at)) return row;
    return { ...row, ...edit } as unknown as T;
  });
  // תמלול שהשמירה שלו בענן נכשלה: קיים רק במחשב, ועדיין צריך להופיע
  const unsaved = pending.filter(t => !cloudIds.has(t.id)) as unknown as T[];
  return [...unsaved, ...merged];
}

/** כותב רשומות מהענן לעותק המקומי. מחזיר כמה רשומות נכתבו בפועל. */
export async function storeCloudTranscripts(rows: CloudTranscriptRow[]): Promise<number> {
  if (!rows.length || !(await isDbAvailable())) return 0;
  let written = 0;
  await db.transaction('rw', db.transcripts, async () => {
    const existing = await db.transcripts.bulkGet(rows.map(row => row.id));
    const toWrite: LocalTranscript[] = [];
    rows.forEach((row, index) => {
      const local = existing[index];
      if (local?._dirty) return;                   // עריכה מקומית שעוד לא עלתה לענן קודמת
      if (localCopyIsCurrent(row, local)) return;
      toWrite.push(cloudRowForLocal(row, local));
    });
    if (toWrite.length > 0) await db.transcripts.bulkPut(toWrite);
    written = toWrite.length;
  });
  return written;
}

/** Pull transcripts from cloud → local DB */
export async function syncTranscriptsDown(userId: string): Promise<void> {
  if (!(await isDbAvailable())) return;

  const meta = await db.syncMeta.get('transcripts');
  const lastSynced = meta?.last_cloud_updated_at || '1970-01-01T00:00:00Z';

  const { data, error } = await supabase
    .from('transcripts')
    .select('*')
    .gt('updated_at', lastSynced)
    .order('updated_at', { ascending: true })
    .limit(500);

  if (error || !data?.length) return;

  await storeCloudTranscripts(data as unknown as CloudTranscriptRow[]);
  await db.syncMeta.put({
    id: 'transcripts',
    last_synced_at: new Date().toISOString(),
    last_cloud_updated_at: data[data.length - 1].updated_at,
  });

  debugLog.info('Sync', `Pulled ${data.length} transcripts from cloud`);
}

/** Push locally dirty transcripts → cloud */
async function pushDirtyTranscripts(userId: string): Promise<void> {
  if (!(await isDbAvailable())) return;

  // Handle deletes first
  const deleted = await db.transcripts.where('_deleted').equals(1).toArray();
  for (const t of deleted) {
    const { error } = await supabase.from('transcripts').delete().eq('id', t.id);
    if (!error) await db.transcripts.delete(t.id);
  }

  // Handle inserts/updates
  /*
    הסימון "ממתין להעלאה" נשמר כערך אמת/שקר, וערך כזה אינו נכנס לאינדקס של מסד
    הנתונים של הדפדפן. החיפוש הקודם דרך האינדקס (‎equals(1)‎) לא מצא אף רשומה,
    ולכן עריכה שנעשתה בלי חיבור לרשת מעולם לא עלתה לענן. כאן קוראים את השדה עצמו.
    תמלול שסומן "במחשב הזה בלבד" אינו עולה לענן לעולם.
  */
  const dirty = await db.transcripts
    .filter(t => t._dirty === true && !t._deleted && !t.local_only)
    .toArray();
  if (dirty.length > 0) {
    const { data: cloudRows, error: lookupError } = await supabase
      .from('transcripts')
      .select('id, updated_at')
      .in('id', dirty.map(t => t.id));
    if (lookupError) return; // אין חיבור לענן — ננסה בסבב הבא
    const cloudUpdatedAt = new Map((cloudRows || []).map(r => [r.id, r.updated_at as string | null]));

    for (const t of dirty) {
      // הגרסה בענן חדשה יותר (נערכה ממכשיר אחר): היא קובעת, והעותק המקומי יתעדכן ממנה
      if (cloudIsNewer(cloudUpdatedAt.get(t.id), t.updated_at)) {
        await db.transcripts.update(t.id, { _dirty: false });
        continue;
      }
      const { id, audio_blob, local_only, _dirty, _deleted, word_timings, ...row } = t;
      const { error } = await supabase
        .from('transcripts')
        .upsert({ id, ...row, word_timings: word_timings as any ?? null, updated_at: new Date().toISOString() } as any, { onConflict: 'id' });

      if (!error) {
        await db.transcripts.update(id, { _dirty: false });
      } else {
        debugLog.warn('Sync', `Upload of pending transcript ${id} failed`, error.message);
      }
    }
  }

  if (deleted.length + dirty.length > 0) {
    debugLog.info('Sync', `Pushed ${dirty.length} upserts, ${deleted.length} deletes`);
  }
}

/** Load transcripts from local DB (fast, offline-capable) */
export async function getLocalTranscripts(userId: string): Promise<LocalTranscript[]> {
  if (!(await isDbAvailable())) return [];
  return db.transcripts
    .where('user_id').equals(userId)
    .and(t => !t._deleted)
    .reverse()
    .sortBy('created_at');
}

/** Save a transcript locally, mark dirty for cloud push */
export async function saveTranscriptLocally(transcript: Omit<LocalTranscript, '_dirty' | '_deleted'>): Promise<void> {
  if (!(await isDbAvailable())) return;
  await db.transcripts.put({ ...transcript, _dirty: true, _deleted: false });
}

/** Update a transcript locally */
export async function updateTranscriptLocally(id: string, updates: Partial<LocalTranscript>): Promise<void> {
  if (!(await isDbAvailable())) return;
  await db.transcripts.update(id, { ...updates, updated_at: new Date().toISOString(), _dirty: true });
}

/** Mark a transcript as deleted locally */
export async function deleteTranscriptLocally(id: string): Promise<void> {
  if (!(await isDbAvailable())) return;
  await db.transcripts.update(id, { _deleted: true, _dirty: false });
}

// ─── Preferences ─────────────────────────────────────────────────

/** Pull preferences from cloud → local DB */
export async function syncPreferencesDown(userId: string): Promise<void> {
  if (!(await isDbAvailable())) return;

  const { data } = await supabase
    .from('user_preferences')
    .select('*')
    .eq('user_id', userId)
    .maybeSingle();

  if (!data) return;

  const existing = await db.preferences.get('current');
  if (existing?._dirty) return; // Don't overwrite local changes

  await db.preferences.put({
    id: 'current',
    user_id: userId,
    font_size: data.font_size ?? 16,
    font_family: data.font_family ?? 'Assistant',
    text_color: data.text_color ?? 'hsl(var(--foreground))',
    line_height: Number(data.line_height) || 1.6,
    sidebar_pinned: data.sidebar_pinned ?? false,
    theme: data.theme ?? 'default',
    engine: (data as Record<string, unknown>).engine as string ?? 'groq',
    source_language: (data as Record<string, unknown>).source_language as string ?? 'auto',
    custom_themes: typeof (data as Record<string, unknown>).custom_themes === 'string'
      ? (data as Record<string, unknown>).custom_themes as string
      : JSON.stringify((data as Record<string, unknown>).custom_themes ?? []),
    editor_columns: (data as Record<string, unknown>).editor_columns as number ?? 1,
    dashboard_view_mode: (data as Record<string, unknown>).dashboard_view_mode as string ?? 'cards',
    folder_view_mode: (data as Record<string, unknown>).folder_view_mode as string ?? 'cards',
    folder_sort_key: (data as Record<string, unknown>).folder_sort_key as string ?? 'date',
    folder_sort_asc: (data as Record<string, unknown>).folder_sort_asc as boolean ?? false,
    player_layout: (data as Record<string, unknown>).player_layout as string ?? 'split',
    tab_settings_json: typeof (data as Record<string, unknown>).tab_settings_json === 'string'
      ? (data as Record<string, unknown>).tab_settings_json as string
      : JSON.stringify((data as Record<string, unknown>).tab_settings_json ?? ''),
    default_ai_model: (data as Record<string, unknown>).default_ai_model as string ?? '',
    cuda_preset: (data as Record<string, unknown>).cuda_preset as string ?? 'balanced',
    cuda_fast_mode: (data as Record<string, unknown>).cuda_fast_mode as boolean ?? true,
    cuda_compute_type: (data as Record<string, unknown>).cuda_compute_type as string ?? 'int8_float16',
    cuda_beam_size: (data as Record<string, unknown>).cuda_beam_size as number ?? 5, // 09.12.2026: נמדד, 5 עדיף
    cuda_no_condition_prev: (data as Record<string, unknown>).cuda_no_condition_prev as boolean ?? true,
    cuda_vad_aggressive: (data as Record<string, unknown>).cuda_vad_aggressive as boolean ?? false,
    cuda_hotwords: (data as Record<string, unknown>).cuda_hotwords as string ?? '',
    cuda_paragraph_threshold: (data as Record<string, unknown>).cuda_paragraph_threshold as number ?? 0,
    cuda_preload_mode: (data as Record<string, unknown>).cuda_preload_mode as string ?? 'preload',
    cuda_cloud_save: (data as Record<string, unknown>).cuda_cloud_save as string ?? 'immediate',
    personal_pronunciation_enabled: (data as Record<string, unknown>).personal_pronunciation_enabled as boolean ?? true,
    loshon_kodesh_enabled: (data as Record<string, unknown>).loshon_kodesh_enabled as boolean ?? false,
    active_pronunciation_profile: (data as Record<string, unknown>).active_pronunciation_profile as string ?? '',
    diarize_enabled: (data as Record<string, unknown>).diarize_enabled as boolean ?? false,
    live_chunk_sec: (data as Record<string, unknown>).live_chunk_sec as number ?? 5,
    live_mic_gain: Number((data as Record<string, unknown>).live_mic_gain) || 3.5,
    pronunciation_layout_mode: (data as Record<string, unknown>).pronunciation_layout_mode as string ?? 'rich',
    updated_at: data.updated_at,
    _dirty: false,
  });
}

/** Push dirty preferences → cloud */
export async function pushDirtyPreferences(userId: string): Promise<void> {
  if (!(await isDbAvailable())) return;

  const prefs = await db.preferences.get('current');
  if (!prefs?._dirty) return;

  let customThemesParsed: unknown = [];
  try { customThemesParsed = JSON.parse(prefs.custom_themes); } catch { /* parse error ok */ }
  let tabSettingsParsed: unknown = null;
  try { if (prefs.tab_settings_json) tabSettingsParsed = JSON.parse(prefs.tab_settings_json); } catch { /* parse error ok */ }

  const { error } = await supabase
    .from('user_preferences')
    .upsert({
      user_id: userId,
      font_size: prefs.font_size,
      font_family: prefs.font_family,
      text_color: prefs.text_color,
      line_height: prefs.line_height,
      sidebar_pinned: prefs.sidebar_pinned,
      theme: prefs.theme,
      engine: prefs.engine,
      source_language: prefs.source_language,
      custom_themes: customThemesParsed,
      editor_columns: prefs.editor_columns,
      dashboard_view_mode: prefs.dashboard_view_mode,
      folder_view_mode: prefs.folder_view_mode,
      folder_sort_key: prefs.folder_sort_key,
      folder_sort_asc: prefs.folder_sort_asc,
      player_layout: prefs.player_layout,
      tab_settings_json: tabSettingsParsed,
      default_ai_model: prefs.default_ai_model || null,
      cuda_preset: prefs.cuda_preset,
      cuda_fast_mode: prefs.cuda_fast_mode,
      cuda_compute_type: prefs.cuda_compute_type,
      cuda_beam_size: prefs.cuda_beam_size,
      cuda_no_condition_prev: prefs.cuda_no_condition_prev,
      cuda_vad_aggressive: prefs.cuda_vad_aggressive,
      cuda_hotwords: prefs.cuda_hotwords,
      cuda_paragraph_threshold: prefs.cuda_paragraph_threshold,
      cuda_preload_mode: prefs.cuda_preload_mode,
      cuda_cloud_save: prefs.cuda_cloud_save,
      personal_pronunciation_enabled: prefs.personal_pronunciation_enabled,
      loshon_kodesh_enabled: prefs.loshon_kodesh_enabled,
      active_pronunciation_profile: prefs.active_pronunciation_profile,
      diarize_enabled: prefs.diarize_enabled,
      live_chunk_sec: prefs.live_chunk_sec,
      live_mic_gain: prefs.live_mic_gain,
      pronunciation_layout_mode: prefs.pronunciation_layout_mode,
      updated_at: new Date().toISOString(),
    } as any, { onConflict: 'user_id' });

  if (error) {
    // Fallback: save without CUDA columns if they don't exist yet
    const { error: error2 } = await supabase
      .from('user_preferences')
      .upsert({
        user_id: userId,
        font_size: prefs.font_size,
        font_family: prefs.font_family,
        text_color: prefs.text_color,
        line_height: prefs.line_height,
        sidebar_pinned: prefs.sidebar_pinned,
        theme: prefs.theme,
        engine: prefs.engine,
        source_language: prefs.source_language,
        custom_themes: customThemesParsed,
        editor_columns: prefs.editor_columns,
        updated_at: new Date().toISOString(),
      } as any, { onConflict: 'user_id' });

    if (!error2) {
      await db.preferences.update('current', { _dirty: false });
    }
  } else {
    await db.preferences.update('current', { _dirty: false });
  }
}

/** Get preferences from local DB */
export async function getLocalPreferences(): Promise<LocalPreferences | null> {
  if (!(await isDbAvailable())) return null;
  return (await db.preferences.get('current')) ?? null;
}

/** Save preferences locally */
export async function savePreferencesLocally(prefs: Omit<LocalPreferences, '_dirty'>): Promise<void> {
  if (!(await isDbAvailable())) return;
  await db.preferences.put({ ...prefs, _dirty: true });
}

// ─── API Keys ────────────────────────────────────────────────────

/** Pull API keys from cloud → local DB */
export async function syncApiKeysDown(userId: string): Promise<void> {
  if (!(await isDbAvailable())) return;

  const { data } = await supabase
    .from('user_api_keys')
    .select('*')
    .eq('user_identifier', userId)
    .maybeSingle();

  if (!data) return;

  const existing = await db.apiKeys.get('current');
  if (existing?._dirty) return;

  await db.apiKeys.put({
    id: 'current',
    user_identifier: userId,
    openai_key: data.openai_key || '',
    google_key: data.google_key || '',
    groq_key: data.groq_key || '',
    claude_key: data.claude_key || '',
    assemblyai_key: data.assemblyai_key || '',
    deepgram_key: data.deepgram_key || '',
    updated_at: data.updated_at,
    _dirty: false,
  });
}

/** Push dirty API keys → cloud */
async function pushDirtyApiKeys(userId: string): Promise<void> {
  if (!(await isDbAvailable())) return;

  const keys = await db.apiKeys.get('current');
  if (!keys?._dirty) return;

  const { error } = await supabase
    .from('user_api_keys')
    .upsert({
      user_identifier: userId,
      openai_key: keys.openai_key,
      google_key: keys.google_key,
      groq_key: keys.groq_key,
      claude_key: keys.claude_key,
      assemblyai_key: keys.assemblyai_key,
      deepgram_key: keys.deepgram_key,
    }, { onConflict: 'user_identifier' });

  if (!error) {
    await db.apiKeys.update('current', { _dirty: false });
  }
}

/** Get API keys from local DB */
export async function getLocalApiKeys(): Promise<LocalApiKeys | null> {
  if (!(await isDbAvailable())) return null;
  return (await db.apiKeys.get('current')) ?? null;
}

/** Save API keys locally */
export async function saveApiKeysLocally(keys: Omit<LocalApiKeys, '_dirty'>): Promise<void> {
  if (!(await isDbAvailable())) return;
  await db.apiKeys.put({ ...keys, _dirty: true });
}

// ─── Cloud delete detection ──────────────────────────────────────
// Handles records deleted in cloud but still in local DB

/*
  אילו רשומות מקומיות נמחקו בענן.

  הבדיקה נעשית רק מול העמוד הראשון של רשימת הענן (החדשים ביותר, ראה
  cloudTranscriptPages). כשהעמוד מלא, תמלול ישן יותר שחסר בו לא נמחק — הוא פשוט
  מחוץ לחלון. בלי ההבחנה הזאת, מי שיש לו יותר תמלולים מגודל העמוד היה מאבד בכל
  טעינה את העותק המקומי של הישנים, כולל השמע ששמור רק במחשב. העמודים הישנים
  שנטענים אחר כך ברקע רק מוסיפים, ולעולם לא מגיעים לכאן.
  cloudWindowStart הוא זמן היצירה של התמלול הישן ביותר בעמוד מלא;
  null אומר שהעמוד לא מלא והרשימה שלמה.
*/
export function idsDeletedInCloud(
  localRows: Array<Pick<LocalTranscript, 'id' | 'created_at' | '_dirty' | '_deleted' | 'local_only'>>,
  cloudIds: Set<string>,
  cloudWindowStart: string | null = null,
): string[] {
  const windowStart = cloudWindowStart ? new Date(cloudWindowStart).getTime() : null;
  return localRows
    .filter(row => !row._dirty && !row._deleted && !row.local_only)
    .filter(row => !cloudIds.has(row.id))
    .filter(row => windowStart === null || new Date(row.created_at).getTime() >= windowStart)
    .map(row => row.id);
}

export async function reconcileDeletedTranscripts(
  userId: string,
  cloudIds: Set<string>,
  cloudWindowStart: string | null = null,
): Promise<void> {
  if (!(await isDbAvailable())) return;
  const localRows = await db.transcripts.where('user_id').equals(userId).toArray();
  const toDelete = idsDeletedInCloud(localRows, cloudIds, cloudWindowStart);
  if (toDelete.length > 0) {
    await db.transcripts.bulkDelete(toDelete);
    debugLog.info('Sync', `Removed ${toDelete.length} locally that were deleted from cloud`);
  }
}
