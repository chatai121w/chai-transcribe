import { supabase } from '@/integrations/supabase/client';

/** האם תמלול כלשהו בענן עדיין מחובר לקובץ השמע. כשהבדיקה נכשלת — מניחים שכן, ולא מוחקים. */
export async function isAudioStillUsed(audioPath: string): Promise<boolean> {
  try {
    const { data, error } = await supabase
      .from('transcripts')
      .select('id')
      .eq('audio_file_path', audioPath)
      .limit(1);
    if (error) return true;
    return (data || []).length > 0;
  } catch {
    return true;
  }
}
