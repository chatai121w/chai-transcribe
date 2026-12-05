/**
 * "בדיקה בשמיעה" מתוך העורך (05.12.2026).
 *
 * פותח את דף ההשוואה בשמיעה (scripts/listen_compare_page.html, מוגש משרת התמלול המקומי) על התמלול
 * שבעורך: רק המקומות שבהם הנוסחים חלוקים, עם השמעה של כל מקום, הכרעה, סימון מילים ושמירה אוטומטית
 * במחשב. בסוף "שלח לעורך" מחזיר את הטקסט הסופי — והוא נשמר כגרסה; התיקונים המפורשים נכנסים ללימוד
 * התיקונים הקיים (בביטחון נמוך: רק תיקון שחוזר יוחל אוטומטית), והקטעים שאושרו לאימון — לחומר האימון.
 *
 * רק במחשב הזה: הכפתור מוצג רק כשהאתר פתוח מקומית, והשרת דוחה בקשות ממקום אחר. שום הכרעה לא יוצאת
 * מהמחשב. לפני שנבנה נבדק שאין באתר מסך כזה: המסך במעבדה (שלושה נוסחים, בלי שמירת הכרעות) והשוואת
 * הגרסאות בעורך (שתי גרסאות, בלי השמעה) — והיכולות שהיו רק במעבדה הועברו לדף.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { Headphones, Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { toast } from '@/hooks/use-toast';
import { getServerUrl } from '@/lib/serverConfig';
import { modelLabel } from '@/lib/transcriptionModels';
import { learnFromCorrections } from '@/utils/correctionLearning';
import { extractAudioSegment } from '@/lib/audioSegment';
import { addApprovedLoraPair } from '@/hooks/useLoraTraining';
import { buildApprovedAsrMetadata } from '@/lib/asrDatasetMetadata';
import type { TextVersion } from '@/components/TextEditHistory';
import type { WordTiming } from '@/components/SyncAudioPlayer';

export interface ListenReviewVersion extends TextVersion {
  wordTimings?: WordTiming[] | null;
}

interface Props {
  transcriptId: string | null;
  title: string;
  versions: ListenReviewVersion[];
  audioBlob: Blob | null;
  audioFileName?: string;
  recordingFingerprint?: string | null;
  onApply: (text: string, label: string) => void;
}

interface ApplyMessage {
  type: 'listen-review-apply';
  review: string;
  text: string;
  corrections: Array<{ original: string; corrected: string }>;
  gold: Array<{ start: number; end: number; text: string; spot: number; errtype?: string }>;
  summary: { n: number; rows: Array<{ name: string; right: number }> };
}

/** האם האתר פתוח במחשב הזה עצמו (רק אז יש טעם בכפתור — השרת דוחה כל מקום אחר). */
export function isLocalPage(hostname = window.location.hostname): boolean {
  return ['localhost', '127.0.0.1', '::1', '[::1]'].includes(hostname);
}

/** שם קצר וברור לנוסח: שם המנוע בעברית, או סוג התיקון. */
export function versionName(version: ListenReviewVersion): string {
  const label = `${version.actionLabel || ''} ${version.customPrompt || ''}`;
  if (version.source === 'ai-fix' || version.source?.startsWith('ai-')) {
    if (label.includes('דיוק מרבי')) return 'דיוק מרבי';
    if (label.includes('שיעור תורה')) return 'תיקון שיעור';
    return (version.actionLabel || version.customPrompt || 'תיקון').slice(0, 24);
  }
  const model = /\(([^)]+)\)/.exec(version.engineLabel || '')?.[1] || version.engineLabel || '';
  const name = model ? modelLabel(model) : '';
  if (version.id === 'current-original') return name ? `מקורי · ${name}` : 'תמלול מקורי';
  if (version.id === 'current-edited') return 'הטקסט בעורך';
  return name || (version.customPrompt || 'נוסח').slice(0, 24);
}

export function ListenReviewButton({ transcriptId, title, versions, audioBlob, audioFileName, recordingFingerprint, onApply }: Props) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [frameUrl, setFrameUrl] = useState<string | null>(null);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [mainId, setMainId] = useState<string>('');
  const [baseId, setBaseId] = useState<string>('');
  const [externalText, setExternalText] = useState('');
  const [externalName, setExternalName] = useState('מילאי');
  const handled = useRef(new Set<string>());

  const usable = useMemo(() => versions.filter((v) => v.text?.trim()), [versions]);
  const timed = useMemo(() => usable.filter((v) => (v.wordTimings?.length || 0) > 0), [usable]);
  const names = useMemo(() => {
    const seen = new Map<string, number>();
    return Object.fromEntries(usable.map((v) => {
      const base = versionName(v), n = (seen.get(base) || 0) + 1;
      seen.set(base, n);
      return [v.id, n > 1 ? `${base} ${n}` : base];
    }));
  }, [usable]);

  // ברירת מחדל: כל המנועים עם זמנים + התיקון האחרון של "דיוק מרבי"; הראשי — המקורי; הבסיס — התיקון
  useEffect(() => {
    if (!open || frameUrl) return;
    const fixes = usable.filter((v) => v.source === 'ai-fix' && /דיוק מרבי|שיעור תורה/.test(`${v.actionLabel} ${v.customPrompt}`));
    const lastFix = fixes.at(-1);
    setPicked(Object.fromEntries(usable.map((v) => [v.id, timed.includes(v) || v.id === lastFix?.id])));
    const main = timed.find((v) => v.id === 'current-original') || timed[0];
    setMainId(main?.id || '');
    setBaseId(lastFix?.id || main?.id || '');
  }, [open, frameUrl, usable, timed]);

  const frameOrigin = useMemo(() => {
    try { return new URL(getServerUrl().replace(/\/$/, '') + '/', window.location.href).origin; } catch { return window.location.origin; }
  }, [open]);

  // התשובה מהדף: הטקסט הסופי, התיקונים ללימוד והקטעים לאימון
  useEffect(() => {
    if (!open) return;
    const listen = async (event: MessageEvent) => {
      const data = event.data as ApplyMessage;
      if (event.origin !== frameOrigin || data?.type !== 'listen-review-apply') return;
      const key = `${data.review}:${data.text.length}:${data.corrections.length}:${data.gold.length}`;
      if (handled.current.has(key)) return;
      handled.current.add(key);
      onApply(data.text, `נבדק בשמיעה (${data.summary.n} הכרעות)`);
      const now = Date.now();
      learnFromCorrections(data.corrections.map((c) => ({
        original: c.original, corrected: c.corrected, frequency: 1, engine: 'בדיקה בשמיעה',
        category: c.original.includes(' ') || c.corrected.includes(' ') ? 'phrase' : 'word',
        confidence: 0.3, note: 'מבדיקה בשמיעה', createdAt: now, lastUsed: now,
      })));
      let sent = 0;
      if (data.gold.length && audioBlob && recordingFingerprint) {
        const file = new File([audioBlob], audioFileName || 'audio.mp3', { type: audioBlob.type || 'audio/mpeg' });
        for (const g of data.gold) {
          try {
            const clip = await extractAudioSegment(file, g.start, g.end, { forceWav: true });
            await addApprovedLoraPair(clip, g.text, 'approved-ground-truth', buildApprovedAsrMetadata({
              recordingFingerprint, sourceKind: 'listen-review', sourceRef: transcriptId || data.review,
              sourceLabel: title || 'בדיקה בשמיעה', teacherEngines: data.summary.rows.map((r) => r.name),
              qualityTier: 'gold', labelSource: 'human-approved', reviewStatus: 'approved',
              startSeconds: g.start, endSeconds: g.end,
            }));
            sent++;
          } catch (error) {
            console.warn('[listen-review] training clip failed', error);
          }
        }
      }
      toast({
        title: 'הבדיקה בשמיעה הוחלה',
        description: `נשמרה גרסה חדשה · ${data.corrections.length} תיקונים ללימוד · ${sent} קטעים לאימון`,
      });
    };
    window.addEventListener('message', listen);
    return () => window.removeEventListener('message', listen);
  }, [open, frameOrigin, onApply, audioBlob, audioFileName, recordingFingerprint, transcriptId, title]);

  const start = async () => {
    if (!audioBlob) return;
    const chosen = usable.filter((v) => picked[v.id]);
    if (chosen.length + (externalText.trim() ? 1 : 0) < 2) {
      toast({ title: 'צריך לפחות שני נוסחים', variant: 'destructive' });
      return;
    }
    setBusy(true);
    try {
      const list = chosen.map((v) => ({ name: names[v.id], text: v.text, word_timings: v.wordTimings || null }));
      if (externalText.trim()) list.push({ name: externalName.trim() || 'חיצוני', text: externalText.trim(), word_timings: null });
      const form = new FormData();
      form.append('versions', JSON.stringify(list));
      form.append('main', names[mainId] || '');
      form.append('base', names[baseId] || '');
      form.append('transcript_id', transcriptId || `local-${Date.now()}`);
      form.append('title', title || '');
      form.append('audio', audioBlob, audioFileName || 'audio.mp3');
      const base = getServerUrl().replace(/\/$/, '');
      const res = await fetch(`${base}/listen/create`, { method: 'POST', body: form });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `שגיאה ${res.status}`);
      setFrameUrl(new URL(base + data.url, window.location.href).toString());
      if (data.existing) toast({ title: 'נפתחה הבדיקה הקיימת', description: 'כבר יש בה הכרעות, ולכן היא לא נבנתה מחדש.' });
    } catch (error) {
      toast({ title: 'פתיחת הבדיקה נכשלה', description: error instanceof Error ? error.message : 'שגיאה', variant: 'destructive' });
    } finally {
      setBusy(false);
    }
  };

  if (!isLocalPage()) return null;
  const canOpen = !!audioBlob && timed.length >= 1 && usable.length >= 2;

  return (
    <>
      <Button variant="outline" size="sm" className="h-7 gap-1 text-xs" disabled={!canOpen} onClick={() => setOpen(true)}
        title={canOpen ? 'רק המקומות שבהם הנוסחים חלוקים, עם השמעה של כל מקום. ההכרעות נשמרות במחשב.'
          : 'צריך את ההקלטה ולפחות שני נוסחים (למשל אחרי "דיוק מרבי")'}>
        <Headphones className="h-3.5 w-3.5" />בדיקה בשמיעה
      </Button>
      <Dialog open={open} onOpenChange={(value) => { setOpen(value); if (!value) setFrameUrl(null); }}>
        <DialogContent dir="rtl" className={frameUrl
          ? '!top-2 h-[calc(100vh-1rem)] w-[calc(100vw-1rem)] max-w-none !translate-y-0 p-2'
          : 'max-w-2xl text-right'}>
          {frameUrl ? (
            <iframe title="בדיקה בשמיעה" src={frameUrl} className="h-full w-full rounded-md border-0" allow="autoplay; clipboard-write" />
          ) : (
            <>
              <DialogHeader className="text-right">
                <DialogTitle>🎧 בדיקה בשמיעה</DialogTitle>
                <DialogDescription>בחר אילו נוסחים להשוות. יוצגו רק המקומות שבהם הם חלוקים, וכל מקום יושמע. ההכרעות נשמרות במחשב הזה בלבד.</DialogDescription>
              </DialogHeader>
              <div className="max-h-[50vh] space-y-1 overflow-y-auto rounded-md border p-2 text-sm">
                {usable.map((v) => (
                  <label key={v.id} className="flex items-center gap-2 rounded px-1 py-1 hover:bg-muted/50">
                    <input type="checkbox" checked={!!picked[v.id]} onChange={(e) => setPicked((p) => ({ ...p, [v.id]: e.target.checked }))} />
                    <span className="flex-1">{names[v.id]}<span className="ms-2 text-xs text-muted-foreground">{v.wordCount || v.text.split(/\s+/).length} מילים{v.wordTimings?.length ? ' · עם זמנים' : ''}</span></span>
                    {v.wordTimings?.length ? (
                      <span className="text-xs"><input type="radio" name="main" checked={mainId === v.id} onChange={() => setMainId(v.id)} /> ראשי</span>
                    ) : null}
                    <span className="text-xs"><input type="radio" name="base" checked={baseId === v.id} onChange={() => setBaseId(v.id)} /> בסיס</span>
                  </label>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">ראשי — נותן את הזמנים להשמעה. בסיס — עליו יוחלו ההכרעות בסוף (בדרך כלל "דיוק מרבי").</p>
              <details className="text-sm">
                <summary className="cursor-pointer">הוסף תמלול חיצוני (למשל מילאי)</summary>
                <div className="mt-2 space-y-2">
                  <input className="w-full rounded border px-2 py-1" value={externalName} onChange={(e) => setExternalName(e.target.value)} placeholder="שם" />
                  <textarea className="h-28 w-full rounded border p-2" value={externalText} onChange={(e) => setExternalText(e.target.value)} placeholder="הדבק כאן את הטקסט" />
                </div>
              </details>
              <div className="flex justify-start gap-2">
                <Button onClick={() => void start()} disabled={busy}>
                  {busy ? <Loader2 className="me-1 h-4 w-4 animate-spin" /> : <Headphones className="me-1 h-4 w-4" />}פתח בדיקה
                </Button>
                <Button variant="outline" onClick={() => setOpen(false)}>ביטול</Button>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
