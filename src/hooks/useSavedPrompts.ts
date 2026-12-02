/**
 * ההנחיות האישיות של המשתמש — רשימה אחת, לספריית ההנחיות ולפעולות שבעורך.
 *
 * עד 02.12.2026 היו שתי רשימות שלא הכירו זו את זו: ספריית ההנחיות נשמרה בענן, והפעולות שנוצרו
 * בעורך נשמרו בדפדפן בלבד ואבדו במעבר למחשב אחר. הפעולות הישנות עוברות לכאן בטעינה הראשונה.
 */
import { useCallback, useEffect, useSyncExternalStore } from 'react';
import { supabase } from '@/integrations/supabase/client';
import { useAuth } from '@/contexts/AuthContext';
import { shareInFlight } from '@/lib/shareInFlight';
import { toast } from '@/hooks/use-toast';

export interface SavedPrompt {
  id: string;
  label: string;
  prompt: string;
  category: string;
}

type NewPrompt = Omit<SavedPrompt, 'id'>;

export const DEFAULT_PROMPT_CATEGORY = 'מותאם אישי';
const STORAGE_KEY = 'custom_prompts_library';
const LEGACY_ACTIONS_KEY = 'ai_editor_custom_actions_v1';
const ICONS_KEY = 'ai_editor_action_icons_v1';

const LEGACY_CATEGORIES: Record<string, string> = {
  language: 'ניסוח ושפה', structure: 'מבנה', length: 'אורך', special: 'מיוחד', custom: DEFAULT_PROMPT_CATEGORY,
};

const sameKey = (p: { label: string; prompt: string }) => `${p.label}||${p.prompt}`;
/** שורה שעוד לא הגיעה לענן. */
const isLocalId = (id: string) => id.startsWith('custom-');

function readJson<T>(key: string, fallback: T): T {
  try { return (JSON.parse(localStorage.getItem(key) || 'null') as T) ?? fallback; } catch { return fallback; }
}
function writeJson(key: string, value: unknown): void {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* אין אחסון */ }
}

/** הסמל שנבחר לפעולה. נשמר במחשב בלבד: בענן אין לו מקום. */
export const promptIcon = (p: { label: string; prompt: string }): string | undefined =>
  readJson<Record<string, string>>(ICONS_KEY, {})[sameKey(p)];
export function setPromptIcon(p: { label: string; prompt: string }, icon: string): void {
  writeJson(ICONS_KEY, { ...readJson<Record<string, string>>(ICONS_KEY, {}), [sameKey(p)]: icon });
}

/** מעביר פעולות ישנות מהעורך לרשימה המשותפת. קודם כותב במקום החדש, ורק אז מנקה את הישן. */
export function moveLegacyActions(): void {
  const actions = readJson<Array<NewPrompt & { id: string; builtin: boolean; icon?: string }>>(LEGACY_ACTIONS_KEY, []);
  if (!Array.isArray(actions)) return;
  const own = actions.filter((a) => a && !a.builtin && a.label && a.prompt);
  if (own.length === 0) return;
  const saved = readJson<SavedPrompt[]>(STORAGE_KEY, []);
  const known = new Set(saved.map(sameKey));
  const moved = own.filter((a) => !known.has(sameKey(a))).map((a, i) => ({
    id: `custom-${Date.now()}-${i}`, label: a.label, prompt: a.prompt,
    category: LEGACY_CATEGORIES[a.category] ?? DEFAULT_PROMPT_CATEGORY,
  }));
  writeJson(STORAGE_KEY, [...saved, ...moved]);
  if (readJson<SavedPrompt[]>(STORAGE_KEY, []).length < saved.length + moved.length) return;
  own.forEach((a) => { if (a.icon) setPromptIcon(a, a.icon); });
  writeJson(LEGACY_ACTIONS_KEY, actions.filter((a) => a.builtin));
}

// ── מצב אחד לכל המסכים ─────────────────────────────────────
interface State { prompts: SavedPrompt[] }
let state: State = { prompts: [] };
const listeners = new Set<() => void>();
function setState(next: Partial<State>): void {
  state = { ...state, ...next };
  if (next.prompts) writeJson(STORAGE_KEY, next.prompts);
  listeners.forEach((listener) => listener());
}
const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; };

// הטבלה אינה מופיעה בקובץ הטיפוסים שנוצר מהמסד
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const table = () => (supabase as any).from('user_prompts');
const COLUMNS = 'id,label,prompt,category';

async function load(userId: string | null): Promise<void> {
  moveLegacyActions();
  const local = readJson<SavedPrompt[]>(STORAGE_KEY, []);
  setState({ prompts: local });
  if (!userId) return;
  try {
    await shareInFlight(`prompts:${userId}`, async () => {
      const { data, error } = await table().select(COLUMNS).order('created_at', { ascending: true });
      if (error) throw error;
      let cloud = (data || []) as SavedPrompt[];
      const known = new Set(cloud.map(sameKey));
      // רק מה שנוצר כאן ועוד לא עלה. שורה שנמחקה במחשב אחר נשארה בעותק המקומי, ואסור להחזיר אותה
      const waiting = local.filter((p) => isLocalId(p.id) && !known.has(sameKey(p)));
      if (waiting.length > 0) {
        const { data: added, error: addError } = await table()
          .insert(waiting.map(({ label, prompt, category }) => ({ user_id: userId, label, prompt, category })))
          .select(COLUMNS);
        cloud = [...cloud, ...(addError ? waiting : (added as SavedPrompt[]))];
      }
      setState({ prompts: cloud });
    });
  } catch (err) {
    console.warn('[SavedPrompts] cloud load failed, using local:', err);
  }
}

export function useSavedPrompts() {
  const { user } = useAuth();
  const userId = user?.id ?? null;
  const snapshot = useSyncExternalStore(subscribe, () => state);

  useEffect(() => { void load(userId); }, [userId]);

  /** מחזיר את השורה, ואם היא הגיעה לענן. */
  const add = useCallback(async (item: NewPrompt): Promise<{ row: SavedPrompt; inCloud: boolean }> => {
    let row: SavedPrompt | null = null;
    if (userId) {
      const { data, error } = await table().insert({ user_id: userId, ...item }).select(COLUMNS).single();
      if (error) toast({ title: 'שמירה מקומית בלבד', description: 'לא ניתן לשמור בענן כרגע', variant: 'destructive' });
      else row = data as SavedPrompt;
    }
    const inCloud = row !== null;
    row ??= { id: `custom-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, ...item };
    setState({ prompts: [...state.prompts, row] });
    return { row, inCloud };
  }, [userId]);

  const update = useCallback(async (id: string, patch: Partial<NewPrompt>): Promise<boolean> => {
    if (userId && !isLocalId(id)) {
      const { error } = await table().update(patch).eq('id', id);
      if (error) {
        toast({ title: 'העדכון נכשל', description: 'לא ניתן לעדכן בענן כרגע. ההנחיה לא שונתה.', variant: 'destructive' });
        return false;
      }
    }
    setState({ prompts: state.prompts.map((p) => (p.id === id ? { ...p, ...patch } : p)) });
    return true;
  }, [userId]);

  const remove = useCallback(async (id: string): Promise<boolean> => {
    if (userId && !isLocalId(id)) {
      const { error } = await table().delete().eq('id', id);
      if (error) {
        toast({ title: 'המחיקה נכשלה', description: 'לא ניתן למחוק מהענן כרגע. ההנחיה נשארה בספרייה.', variant: 'destructive' });
        return false;
      }
    }
    setState({ prompts: state.prompts.filter((p) => p.id !== id) });
    return true;
  }, [userId]);

  return { prompts: snapshot.prompts, add, update, remove };
}
