/**
 * לשונית "שירותים חיצוניים" בדף ההשוואות: מילאי, אלף בוט ועוד, מול המנועים שלנו,
 * על אותם שיעורי מבחן ובאותו סרגל (03.12.2026).
 *
 * הזרימה: מורידים את שיעור המבחן מכאן, מעלים אותו לשירות, מדביקים או מעלים כאן את
 * התמלול שהשירות החזיר — והשרת המקומי מודד אותו כמו כל מנוע שלנו.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Textarea } from '@/components/ui/textarea';
import { Download, ExternalLink, Loader2, Plus, RefreshCw, Upload } from 'lucide-react';
import { toast } from '@/hooks/use-toast';
import {
  combinedScore,
  fetchExternalOverview,
  importExternalTranscript,
  lessonAudioUrl,
  saveExternalService,
  type ExternalOverview,
  type ImportResult,
} from '@/lib/externalServices';

type Reference = 'dataset' | 'gold';

function Percent({ value, lenient }: { value?: number; lenient?: number }) {
  if (value == null) return <span className="text-muted-foreground">—</span>;
  return (
    <span>
      <b>{value.toFixed(2)}%</b>
      {lenient != null && <span className="ms-1 text-xs text-muted-foreground">(מקל {lenient.toFixed(2)}%)</span>}
    </span>
  );
}

export default function ExternalServicesTab() {
  const [data, setData] = useState<ExternalOverview | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [reference, setReference] = useState<Reference>('dataset');
  const [importFor, setImportFor] = useState<string | null>(null);
  const [lesson, setLesson] = useState('');
  const [pasted, setPasted] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [lastResult, setLastResult] = useState<{ service: string; result: ImportResult } | null>(null);
  const [newService, setNewService] = useState({ name: '', url: '' });

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const next = await fetchExternalOverview();
      // שרת בגרסה אחרת עלול להחזיר מבנה אחר: לא מפילים את הדף, מבקשים להפעיל מחדש
      if (!Array.isArray(next?.services) || !Array.isArray(next?.lessons) || !Array.isArray(next?.rows) || !next?.fixed_lessons) {
        throw new Error('שרת התמלול המקומי פועל בגרסה אחרת של הכלי הזה. הפעל אותו מחדש ונסה שוב.');
      }
      setData(next);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'שגיאה');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const fixed = useMemo(() => Object.keys(data?.fixed_lessons || {}), [data]);
  const hasGold = useMemo(() => (data?.lessons || []).some((item) => item.fixed && item.gold), [data]);
  const sortedRows = useMemo(() => {
    const rows = data?.rows || [];
    // מי שנמדד בכל השיעורים קודם; מדידה חלקית אינה ברת־השוואה למלאה, ולכן אחריהן
    const rank = (row: (typeof rows)[number]) => {
      const combined = combinedScore(row, fixed, reference);
      if (!combined) return -2;
      return combined.complete ? combined.percent : combined.percent - 1000;
    };
    return [...rows].sort((a, b) => rank(b) - rank(a));
  }, [data, fixed, reference]);

  const submit = async () => {
    if (!importFor || !lesson) return;
    if (!file && !pasted.trim()) {
      toast({ title: 'אין מה לייבא', description: 'הדבק את הטקסט שהשירות החזיר, או בחר קובץ.', variant: 'destructive' });
      return;
    }
    setBusy(true);
    try {
      const result = await importExternalTranscript(importFor, lesson, file ? { file } : { text: pasted });
      setLastResult({ service: importFor, result });
      toast({
        title: 'התמלול נמדד',
        description: `${result.scores.dataset?.percent.toFixed(2)}% מילים נכונות מול טקסט המאגר`,
        ...(result.below_record ? { variant: 'destructive' as const } : {}),
      });
      setPasted('');
      setFile(null);
      await load();
    } catch (cause) {
      toast({ title: 'הייבוא נכשל', description: cause instanceof Error ? cause.message : 'שגיאה', variant: 'destructive' });
    } finally {
      setBusy(false);
    }
  };

  const addService = async () => {
    if (!newService.name.trim()) return;
    try {
      await saveExternalService({ name: newService.name.trim(), url: newService.url.trim() });
      setNewService({ name: '', url: '' });
      await load();
    } catch (cause) {
      toast({ title: 'השמירה נכשלה', description: cause instanceof Error ? cause.message : 'שגיאה', variant: 'destructive' });
    }
  };

  if (error) {
    return (
      <Alert variant="destructive" dir="rtl">
        <AlertDescription className="flex items-center justify-between gap-3">
          <span>{error}</span>
          <Button size="sm" variant="outline" onClick={() => void load()}>נסה שוב</Button>
        </AlertDescription>
      </Alert>
    );
  }
  if (!data) {
    return <div className="flex items-center justify-center py-16 text-muted-foreground"><Loader2 className="me-2 h-5 w-5 animate-spin" />טוען…</div>;
  }

  return (
    <div className="space-y-5" dir="rtl">
      <Alert>
        <AlertDescription className="space-y-1 text-sm">
          <p>
            כאן משווים שירותי תמלול חיצוניים למנועים שלנו, על אותם שיעורי מבחן ובאותו סרגל בדיוק.
            מורידים שיעור מבחן, מעלים אותו לשירות, ומייבאים כאן את התמלול שהשירות החזיר.
          </p>
          <p className="font-semibold">לשירותים חיצוניים מעלים רק את שיעורי המבחן שכאן — לעולם לא הקלטות פרטיות.</p>
        </AlertDescription>
      </Alert>

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">שיעורי המבחן להעלאה (יחד 31 דקות — נכנס בתקופות הניסיון)</CardTitle></CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {fixed.map((id) => (
            <Button key={id} asChild variant="outline" size="sm" className="gap-1">
              <a href={lessonAudioUrl(id)} download><Download className="h-4 w-4" />{data.fixed_lessons[id]}</a>
            </Button>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-2 pb-2">
          <CardTitle className="text-base">התוצאות: כל השירותים מול המנועים שלנו</CardTitle>
          <div className="flex items-center gap-2">
            <Select value={reference} onValueChange={(value) => setReference(value as Reference)}>
              <SelectTrigger className="h-8 w-[230px] text-xs" aria-label="מול איזה טקסט נכון"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="dataset">מול טקסט המאגר (נוצר במכונה)</SelectItem>
                <SelectItem value="gold" disabled={!hasGold}>מול טקסט שאדם בדק בשמיעה{hasGold ? '' : ' — עוד אין'}</SelectItem>
              </SelectContent>
            </Select>
            <Button size="icon" variant="ghost" className="h-8 w-8" onClick={() => void load()} disabled={loading} aria-label="רענון">
              <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            </Button>
          </div>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="text-right">מערכת</TableHead>
                {fixed.map((id) => <TableHead key={id} className="text-right">{data.fixed_lessons[id]}</TableHead>)}
                <TableHead className="text-right">יחד</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sortedRows.map((row) => {
                const combined = combinedScore(row, fixed, reference);
                return (
                  <TableRow key={`${row.kind}-${row.id}`}>
                    <TableCell className="whitespace-nowrap">
                      {row.name} <Badge variant={row.kind === 'ours' ? 'default' : 'secondary'} className="ms-1">{row.kind === 'ours' ? 'שלנו' : 'חיצוני'}</Badge>
                    </TableCell>
                    {fixed.map((id) => {
                      const score = row.lessons[id]?.[reference];
                      return <TableCell key={id}><Percent value={score?.percent} lenient={score?.lenient_percent} /></TableCell>;
                    })}
                    <TableCell>
                      {combined ? <Percent value={combined.percent} lenient={combined.lenient} /> : <span className="text-muted-foreground">עוד לא נמדד</span>}
                      {combined && !combined.complete && <span className="ms-1 text-xs text-muted-foreground">(חלקי)</span>}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
          <p className="mt-2 text-xs text-muted-foreground">
            "מקל" — בלי לספור הבדלי כתיב מלא וחסר (קורבן/קרבן). שירות שמחליק ניסוח (שהן ← שהם) מפסיד גם בסרגל המקל,
            כי זה כבר לא מילה במילה.
          </p>
        </CardContent>
      </Card>

      <div className="grid gap-3 md:grid-cols-2">
        {data.services.map((service) => (
          <Card key={service.id}>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center justify-between gap-2 text-base">
                <span>{service.name}</span>
                {service.url && (
                  <a href={service.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-normal text-primary">
                    לאתר <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                )}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {service.free && <div>ניסיון: {service.free}</div>}
              {service.price && <div>מחיר: {service.price}</div>}
              {service.notes && <div className="text-muted-foreground">{service.notes}</div>}
              {lastResult?.service === service.id && lastResult.result.below_record && (
                <Alert variant="destructive"><AlertDescription>
                  התוצאה החדשה נמוכה מהשיא של השירות הזה ({lastResult.result.previous_record?.toFixed(2)}%). השיא נשמר בהיסטוריה.
                </AlertDescription></Alert>
              )}
              {importFor === service.id ? (
                <div className="space-y-2 rounded-md border p-2">
                  <Label>איזה שיעור תומלל?</Label>
                  <Select value={lesson} onValueChange={setLesson}>
                    <SelectTrigger aria-label="שיעור המבחן"><SelectValue placeholder="בחר שיעור" /></SelectTrigger>
                    <SelectContent>
                      {fixed.map((id) => <SelectItem key={id} value={id}>{data.fixed_lessons[id]}</SelectItem>)}
                    </SelectContent>
                  </Select>
                  <Textarea value={pasted} onChange={(event) => setPasted(event.target.value)} rows={4}
                    placeholder="הדבק כאן את הטקסט שהשירות החזיר" aria-label="הטקסט שהשירות החזיר" />
                  <div className="flex items-center gap-2 text-xs">
                    <span>או קובץ (טקסט, כתוביות או וורד):</span>
                    <Input type="file" accept=".txt,.srt,.vtt,.docx" className="h-8 text-xs" aria-label="קובץ התמלול"
                      onChange={(event) => setFile(event.target.files?.[0] || null)} />
                  </div>
                  <div className="flex gap-2">
                    <Button size="sm" onClick={() => void submit()} disabled={busy || !lesson} className="gap-1">
                      {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}מדוד
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setImportFor(null)}>ביטול</Button>
                  </div>
                </div>
              ) : (
                <Button size="sm" variant="outline" className="gap-1" onClick={() => { setImportFor(service.id); setLesson(fixed[0] || ''); }}>
                  <Upload className="h-4 w-4" />ייבוא תמלול של השירות
                </Button>
              )}
            </CardContent>
          </Card>
        ))}
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-base">הוספת שירות</CardTitle></CardHeader>
          <CardContent className="space-y-2">
            <Input placeholder="שם השירות" value={newService.name} aria-label="שם השירות"
              onChange={(event) => setNewService((current) => ({ ...current, name: event.target.value }))} />
            <Input placeholder="כתובת האתר" value={newService.url} dir="ltr" aria-label="כתובת האתר"
              onChange={(event) => setNewService((current) => ({ ...current, url: event.target.value }))} />
            <Button size="sm" className="gap-1" onClick={() => void addService()} disabled={!newService.name.trim()}>
              <Plus className="h-4 w-4" />הוסף
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
