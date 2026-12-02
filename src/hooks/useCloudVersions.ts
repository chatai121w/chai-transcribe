import { useState, useEffect, useCallback, useRef } from 'react';
import { supabase } from '@/integrations/supabase/client';
import { useAuth } from '@/contexts/AuthContext';
import { debugLog } from '@/lib/debugLogger';
import { db, isDbAvailable } from '@/lib/localDb';
import type { LocalVersion } from '@/lib/localDb';

export interface CloudVersion {
  id: string;
  transcript_id: string;
  user_id: string;
  text: string;
  source: string;
  engine_label: string | null;
  action_label: string | null;
  version_number: number;
  word_count: number | null;
  created_at: string;
  ai_usage_event_id?: string | null;
  folder_id?: string | null;
  audio_file_path?: string | null;
  word_timings?: Array<{ word: string; start: number; end: number; probability?: number }> | null;
  detected_language?: string | null;
  transcription_job_id?: string | null;
  /** הענן לא קיבל את הגרסה; היא שמורה במחשב הזה בלבד. */
  localOnly?: boolean;
}

/** לכל מסך יש רשימה משלו; אחרי שינוי כולן טוענות מחדש, כדי שלא יוצגו גרסאות שונות. */
function announceVersionsChanged(transcriptId: string | null): void {
  window.dispatchEvent(new CustomEvent('ai-version-saved', { detail: { transcriptId } }));
}

export const useCloudVersions = (transcriptId: string | null) => {
  const { user } = useAuth();
  const [versions, setVersions] = useState<CloudVersion[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  // שתי שמירות ברצף מאותה פעולה קיבלו קודם אותו מספר גרסה, כי המספר חושב מהרשימה הישנה
  const versionsRef = useRef(versions);
  versionsRef.current = versions;

  const fetchVersions = useCallback(async () => {
    if (!transcriptId || !user) return;
    setIsLoading(true);
    try {
      let localVersions: CloudVersion[] = [];
      // 1) Local first
      if (await isDbAvailable()) {
        const local = await db.versions
          .where('transcript_id')
          .equals(transcriptId)
          .sortBy('version_number');
        if (local.length > 0) {
          localVersions = local.map(l => ({
            id: l.id,
            transcript_id: l.transcript_id,
            user_id: l.user_id,
            text: l.text,
            source: l.source,
            engine_label: l.engine_label ?? null,
            action_label: l.action_label ?? null,
            version_number: l.version_number,
            word_count: null,
            created_at: l.created_at,
            ai_usage_event_id: l.ai_usage_event_id ?? null,
            folder_id: l.folder_id ?? null,
            audio_file_path: l.audio_file_path ?? null,
            word_timings: l.word_timings ?? null,
            detected_language: l.detected_language ?? null,
            transcription_job_id: l.transcription_job_id ?? null,
          }));
          // רק כשאין עדיין מה להציג. ברענון, העותק המקומי יכול להיות חלקי, והרשימה הייתה
          // מתקצרת לרגע ומתארכת שוב - כך שלחיצה על שורה פגעה בשורה אחרת
          setVersions(prev => (prev.some(v => v.transcript_id === transcriptId) ? prev : localVersions));
        }
      }

      // 2) Cloud
      const { data, error } = await (supabase
        .from('transcript_versions' as any)
        .select('*')
        .eq('transcript_id', transcriptId)
        .order('version_number', { ascending: true }) as any);

      if (error) throw error;
      const cloud = (data || []) as CloudVersion[];
      const merged = new Map<string, CloudVersion>();
      for (const v of localVersions) merged.set(v.id, v);
      for (const v of cloud) merged.set(v.id, v);
      setVersions(Array.from(merged.values()).sort((a, b) => a.version_number - b.version_number));

      // Sync to local
      if (await isDbAvailable() && cloud.length > 0) {
        const toSync: LocalVersion[] = cloud.map(v => ({
          id: v.id,
          transcript_id: v.transcript_id,
          user_id: v.user_id,
          text: v.text,
          source: v.source,
          engine_label: v.engine_label,
          action_label: v.action_label,
          version_number: v.version_number,
          created_at: v.created_at,
          ai_usage_event_id: v.ai_usage_event_id ?? null,
          folder_id: v.folder_id ?? null,
          audio_file_path: v.audio_file_path ?? null,
          word_timings: v.word_timings ?? null,
          detected_language: v.detected_language ?? null,
          transcription_job_id: v.transcription_job_id ?? null,
          _dirty: false,
        }));
        await db.versions.bulkPut(toSync);
      }
      debugLog.info('Versions', `Loaded ${cloud.length} versions for transcript ${transcriptId}`);
    } catch (err) {
      debugLog.error('Versions', 'Error fetching versions', err instanceof Error ? err.message : String(err));
    } finally {
      setIsLoading(false);
    }
  }, [transcriptId, user]);

  useEffect(() => {
    fetchVersions();
  }, [fetchVersions]);

  useEffect(() => {
    const onSaved = (event: Event) => {
      const detail = (event as CustomEvent<{ transcriptId?: string }>).detail;
      if (!detail?.transcriptId || detail.transcriptId === transcriptId) fetchVersions();
    };
    window.addEventListener('ai-version-saved', onSaved as EventListener);
    return () => window.removeEventListener('ai-version-saved', onSaved as EventListener);
  }, [fetchVersions, transcriptId]);

  // Try to find the most recent matching ai_usage_event for linking
  const findMatchingUsageEventId = useCallback(async (
    actionLabel: string | null,
    engineLabel: string | null,
  ): Promise<string | null> => {
    if (!user) return null;
    try {
      const since = new Date(Date.now() - 30_000).toISOString();
      const q = (supabase
        .from('ai_usage_events' as any)
        .select('id, model, feature, created_at')
        .eq('user_id', user.id)
        .gte('created_at', since)
        .order('created_at', { ascending: false })
        .limit(5) as any);
      const { data } = await q;
      const rows = (data || []) as Array<{ id: string; model: string | null; feature: string | null }>;
      if (!rows.length) return null;
      // Prefer match by model
      if (engineLabel) {
        const byModel = rows.find(r => (r.model || '').includes(engineLabel) || engineLabel.includes(r.model || ''));
        if (byModel) return byModel.id;
      }
      return rows[0].id;
    } catch {
      return null;
    }
  }, [user]);

  const saveVersion = useCallback(async (
    text: string,
    source: string,
    engineLabel?: string | null,
    actionLabel?: string | null,
    options?: {
      audioFilePath?: string | null;
      folderId?: string | null;
      transcriptId?: string | null;
      wordTimings?: Array<{ word: string; start: number; end: number; probability?: number }> | null;
      detectedLanguage?: string | null;
      transcriptionJobId?: string | null;
    },
  ): Promise<CloudVersion | null> => {
    const targetTranscriptId = options?.transcriptId || transcriptId;
    if (!targetTranscriptId || !user) return null;

    const existing = versionsRef.current;
    const nextNumber = existing.length > 0
      ? Math.max(...existing.map(v => v.version_number)) + 1
      : 1;

    const localId = crypto.randomUUID();
    const now = new Date().toISOString();
    const localVersion: LocalVersion = {
      id: localId,
      transcript_id: targetTranscriptId,
      user_id: user.id,
      text,
      source,
      engine_label: engineLabel || null,
      action_label: actionLabel || null,
      version_number: nextNumber,
      created_at: now,
      audio_file_path: options?.audioFilePath ?? null,
      word_timings: options?.wordTimings ?? null,
      detected_language: options?.detectedLanguage ?? null,
      transcription_job_id: options?.transcriptionJobId ?? null,
      folder_id: options?.folderId ?? null,
      _dirty: true,
    };

    // Optimistic local update
    const optimistic: CloudVersion = {
      id: localId,
      transcript_id: targetTranscriptId,
      user_id: user.id,
      text,
      source,
      engine_label: engineLabel || null,
      action_label: actionLabel || null,
      version_number: nextNumber,
      word_count: null,
      created_at: now,
      audio_file_path: options?.audioFilePath ?? null,
      word_timings: options?.wordTimings ?? null,
      detected_language: options?.detectedLanguage ?? null,
      transcription_job_id: options?.transcriptionJobId ?? null,
      folder_id: options?.folderId ?? null,
      ai_usage_event_id: null,
    };
    setVersions(prev => [...prev, optimistic]);
    versionsRef.current = [...existing, optimistic];

    let savedLocally = false;
    // The IndexedDB copy is a cache/offline fallback. A closed, upgrading or
    // quota-limited local database must never prevent the Supabase write.
    try {
      if (await isDbAvailable()) {
        await db.versions.put(localVersion);
        savedLocally = true;
      }
    } catch (localError) {
      debugLog.warn(
        'Versions',
        'Local version cache failed; continuing with cloud save',
        localError instanceof Error ? localError.message : String(localError),
      );
    }

    try {
      // Best-effort link to most-recent matching ai_usage_event
      const usageEventId = await findMatchingUsageEventId(actionLabel || null, engineLabel || null);

      const insertPayload: Record<string, unknown> = {
        transcript_id: targetTranscriptId,
        user_id: user.id,
        text,
        source,
        engine_label: engineLabel || null,
        action_label: actionLabel || null,
        version_number: nextNumber,
        ai_usage_event_id: usageEventId,
        folder_id: options?.folderId ?? null,
        audio_file_path: options?.audioFilePath ?? null,
        word_timings: options?.wordTimings ?? null,
        detected_language: options?.detectedLanguage ?? null,
        transcription_job_id: options?.transcriptionJobId ?? null,
      };

      const { data, error } = await (supabase
        .from('transcript_versions' as any)
        .insert(insertPayload)
        .select()
        .single() as any);

      if (error) throw error;
      const cloudVersion = data as CloudVersion;

      setVersions(prev => prev.map(v => v.id === localId ? cloudVersion : v));

      // Supabase is already committed at this point. Keep local cache cleanup
      // best-effort so it cannot turn a successful cloud save into a failure.
      try {
        if (await isDbAvailable()) {
          await db.versions.delete(localId);
          await db.versions.put({
            ...localVersion,
            id: cloudVersion.id,
            ai_usage_event_id: cloudVersion.ai_usage_event_id ?? null,
            _dirty: false,
          });
        }
      } catch (localError) {
        debugLog.warn(
          'Versions',
          'Cloud version saved but local cache refresh failed',
          localError instanceof Error ? localError.message : String(localError),
        );
      }

      debugLog.info('Versions', `Saved version #${nextNumber} (${source})`);
      announceVersionsChanged(targetTranscriptId);
      return cloudVersion;
    } catch (err) {
      debugLog.error('Versions', 'Error saving version to cloud', err instanceof Error ? err.message : String(err));
      // הענן סירב: שמורה במחשב בלבד, או (כשגם זה נכשל) לא שמורה בשום מקום
      return savedLocally ? { ...optimistic, localOnly: true } : null;
    }
  }, [transcriptId, user, findMatchingUsageEventId]);

  const assignVersionsToFolder = useCallback(async (
    versionIds: string[],
    folderId: string | null,
    audioFilePath?: string | null,
  ): Promise<void> => {
    if (!user || versionIds.length === 0) return;
    const patch: Record<string, unknown> = { folder_id: folderId };
    if (audioFilePath !== undefined) patch.audio_file_path = audioFilePath;
    try {
      const { error } = await (supabase
        .from('transcript_versions' as any)
        .update(patch)
        .in('id', versionIds) as any);
      if (error) throw error;
      setVersions(prev => prev.map(v => versionIds.includes(v.id)
        ? { ...v, folder_id: folderId, audio_file_path: audioFilePath ?? v.audio_file_path }
        : v));
      if (await isDbAvailable()) {
        for (const id of versionIds) {
          const existing = await db.versions.get(id);
          if (existing) {
            await db.versions.put({
              ...existing,
              folder_id: folderId,
              audio_file_path: audioFilePath ?? existing.audio_file_path,
            });
          }
        }
      }
      announceVersionsChanged(transcriptId);
    } catch (err) {
      debugLog.error('Versions', 'Failed to assign folder', err instanceof Error ? err.message : String(err));
      throw err;
    }
  }, [transcriptId, user]);

  const deleteVersion = useCallback(async (id: string): Promise<void> => {
    try {
      // הענן מחזיר שגיאה ולא זורק אותה. קודם הגרסה נעלמה מהמסך גם כשהמחיקה נכשלה, וחזרה ברענון
      const { error } = await (supabase.from('transcript_versions' as any).delete().eq('id', id) as any);
      if (error) throw error;
      if (await isDbAvailable()) await db.versions.delete(id);
      setVersions(prev => prev.filter(v => v.id !== id));
      announceVersionsChanged(transcriptId);
    } catch (err) {
      debugLog.error('Versions', 'Failed to delete version', err instanceof Error ? err.message : String(err));
      throw err;
    }
  }, [transcriptId]);

  const renameVersion = useCallback(async (id: string, newLabel: string): Promise<void> => {
    const label = newLabel.trim() || null;
    setVersions(prev => prev.map(v => v.id === id ? { ...v, action_label: label } : v));
    try {
      const { error } = await (supabase
        .from('transcript_versions' as any)
        .update({ action_label: label })
        .eq('id', id) as any);
      if (error) throw error;
      if (await isDbAvailable()) {
        const existing = await db.versions.get(id);
        if (existing) await db.versions.put({ ...existing, action_label: label });
      }
      announceVersionsChanged(transcriptId);
    } catch (err) {
      debugLog.error('Versions', 'Failed to rename version', err instanceof Error ? err.message : String(err));
      throw err;
    }
  }, [transcriptId]);

  const saveVersionToLocalOnly = useCallback(async (v: CloudVersion): Promise<void> => {
    if (!(await isDbAvailable())) return;
    await db.versions.put({
      id: v.id,
      transcript_id: v.transcript_id,
      user_id: v.user_id,
      text: v.text,
      source: v.source,
      engine_label: v.engine_label,
      action_label: v.action_label,
      version_number: v.version_number,
      created_at: v.created_at,
      ai_usage_event_id: v.ai_usage_event_id ?? null,
      folder_id: v.folder_id ?? null,
      audio_file_path: v.audio_file_path ?? null,
      _dirty: false,
    });
  }, []);

  return {
    versions,
    isLoading,
    saveVersion,
    assignVersionsToFolder,
    deleteVersion,
    renameVersion,
    saveVersionToLocalOnly,
    refetch: fetchVersions,
  };
};
