import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { supabase } from '@/integrations/supabase/client';
import { useAuth } from '@/contexts/AuthContext';
import { toast } from '@/hooks/use-toast';
import { shareInFlight } from '@/lib/shareInFlight';
import { useRefreshAfterAbsence } from '@/hooks/useRefreshAfterAbsence';
import { setFolderPath } from '@/hooks/useCloudTranscripts';

export interface FolderNode {
  id: string;
  user_id: string;
  parent_id: string | null;
  name: string;
  color: string | null;
  emoji: string | null;
  pinned: boolean;
  position: number;
  drive_folder_id: string | null;
  drive_folder_name: string | null;
  drive_synced_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FolderTreeNode extends FolderNode {
  children: FolderTreeNode[];
  depth: number;
}

/** הנתיב המלא נשמר כטקסט בכל תמלול, ולכן הוא מתעדכן בתיקייה ובכל תיקיות המשנה שלה. */
async function updateTranscriptPaths(rootId: string, folders: FolderNode[]): Promise<void> {
  const pathOf = (id: string | null): FolderNode[] => {
    const path: FolderNode[] = [];
    for (let cur = folders.find(f => f.id === id); cur && !path.includes(cur); cur = folders.find(f => f.id === cur!.parent_id)) path.unshift(cur);
    return path;
  };
  for (const folder of folders) {
    const path = pathOf(folder.id);
    if (path.some(f => f.id === rootId)) await setFolderPath(folder.id, path.map(f => f.name).join(' / '));
  }
}

export const useFolderTree = () => {
  const { user, isAuthenticated } = useAuth();
  const [folders, setFolders] = useState<FolderNode[]>([]);
  const [loading, setLoading] = useState(false);

  const loadedOnce = useRef(false);
  const load = useCallback(async (shared: boolean) => {
    if (!user) return;
    // סימון טעינה רק בפעם הראשונה; רענון ברקע אינו מחליף את מה שמוצג
    if (!loadedOnce.current) setLoading(true);
    try {
      const request = async () => await supabase
        .from('folders' as any)
        .select('*')
        .eq('user_id', user.id)
        .order('pinned', { ascending: false })
        .order('position', { ascending: true })
        .order('name', { ascending: true });
      const { data, error } = await (shared ? shareInFlight(`folders:${user.id}`, request) : request());
      if (error) throw error;
      setFolders((data || []) as unknown as FolderNode[]);
      loadedOnce.current = true;
    } catch (e: any) {
      toast({ title: 'שגיאה בטעינת תיקיות', description: e.message, variant: 'destructive' });
    } finally {
      setLoading(false);
    }
  }, [user]);
  // אחרי שינוי תמיד פנייה חדשה, כדי לא לקבל את המצב שלפניו
  const refetch = useCallback(() => load(false), [load]);

  useEffect(() => { if (isAuthenticated) load(true); }, [isAuthenticated, load]);
  useRefreshAfterAbsence(() => { if (isAuthenticated) void load(true); });

  // realtime
  useEffect(() => {
    if (!isAuthenticated || !user) return;
    const ch = supabase
      .channel(`folders-${Math.random().toString(36).slice(2, 8)}`)
      .on('postgres_changes', { event: '*', schema: 'public', table: 'folders', filter: `user_id=eq.${user.id}` }, () => refetch())
      .subscribe();
    return () => { supabase.removeChannel(ch); };
  }, [isAuthenticated, user, refetch]);

  const tree = useMemo<FolderTreeNode[]>(() => {
    const byParent = new Map<string | null, FolderNode[]>();
    folders.forEach(f => {
      const k = f.parent_id;
      if (!byParent.has(k)) byParent.set(k, []);
      byParent.get(k)!.push(f);
    });
    const build = (parent: string | null, depth: number): FolderTreeNode[] => {
      const arr = byParent.get(parent) || [];
      return arr.map(f => ({ ...f, depth, children: build(f.id, depth + 1) }));
    };
    return build(null, 0);
  }, [folders]);

  const createFolder = useCallback(async (input: Partial<FolderNode> & { name: string }) => {
    if (!user) throw new Error('not authed');
    const payload: any = {
      user_id: user.id,
      name: input.name,
      parent_id: input.parent_id ?? null,
      color: input.color ?? null,
      emoji: input.emoji ?? null,
      pinned: input.pinned ?? false,
      position: input.position ?? 0,
    };
    if (input.drive_folder_id !== undefined) payload.drive_folder_id = input.drive_folder_id;
    if (input.drive_folder_name !== undefined) payload.drive_folder_name = input.drive_folder_name;
    if (input.drive_synced_at !== undefined) payload.drive_synced_at = input.drive_synced_at;
    const { data, error } = await supabase.from('folders' as any).insert(payload).select().single();

    if (error) throw error;
    await refetch();
    return data as unknown as FolderNode;
  }, [user, refetch]);

  const updateFolder = useCallback(async (id: string, patch: Partial<FolderNode>) => {
    const { error } = await supabase.from('folders' as any).update(patch).eq('id', id);
    if (error) throw error;
    try {
      const before = folders.find(f => f.id === id);
      const moved = before && ((patch.name !== undefined && patch.name !== before.name)
        || (patch.parent_id !== undefined && patch.parent_id !== before.parent_id));
      if (moved) await updateTranscriptPaths(id, folders.map(f => (f.id === id ? { ...f, ...patch } : f)));
    } finally {
      await refetch();
    }
  }, [folders, refetch]);

  const deleteFolder = useCallback(async (id: string) => {
    const { error } = await supabase.from('folders' as any).delete().eq('id', id);
    if (error) throw error;
    await refetch();
  }, [refetch]);

  const moveFolder = useCallback(async (id: string, newParentId: string | null) => {
    // prevent moving into self/descendants
    const isDescendant = (parent: string | null): boolean => {
      if (!parent) return false;
      if (parent === id) return true;
      const f = folders.find(x => x.id === parent);
      return f ? isDescendant(f.parent_id) : false;
    };
    if (isDescendant(newParentId)) {
      // זורקים ולא רק מודיעים: מי שקרא חייב לדעת שהתיקייה לא זזה. קודם הופיעה אחרי
      // הודעת השגיאה גם "התיקייה הועברה", כי החזרה הרגילה נראתה כמו הצלחה.
      throw new Error('לא ניתן להעביר תיקייה אל תוך עצמה');
    }
    await updateFolder(id, { parent_id: newParentId });
  }, [folders, updateFolder]);

  const togglePin = useCallback(async (id: string) => {
    const f = folders.find(x => x.id === id);
    if (!f) return;
    await updateFolder(id, { pinned: !f.pinned });
  }, [folders, updateFolder]);

  const getPath = useCallback((id: string | null): FolderNode[] => {
    const path: FolderNode[] = [];
    let cur = id;
    while (cur) {
      const f = folders.find(x => x.id === cur);
      if (!f) break;
      path.unshift(f);
      cur = f.parent_id;
    }
    return path;
  }, [folders]);

  return { folders, tree, loading, refetch, createFolder, updateFolder, deleteFolder, moveFolder, togglePin, getPath };
};
