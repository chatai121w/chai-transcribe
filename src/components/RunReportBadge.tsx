import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';
import { describeRunReport, type RunReport } from '@/lib/runReport';

const TONES = {
  ok: 'border-green-500/40 text-green-700 dark:text-green-400',
  info: 'border-blue-500/40 text-blue-700 dark:text-blue-400',
  warn: 'border-amber-500/60 bg-amber-500/10 text-amber-800 dark:text-amber-300',
};

/** סימון התנאים שבהם רץ התמלול. hideNormal: לא תופס מקום כשהכול כרגיל. */
export function RunReportBadge({ report, hideNormal = false, className }: {
  report?: RunReport | null;
  hideNormal?: boolean;
  className?: string;
}) {
  const text = describeRunReport(report);
  if (!text || (hideNormal && text.tone === 'ok')) return null;
  return (
    <Badge variant="outline" className={cn('text-[10px]', TONES[text.tone], className)} title={text.description}
      data-testid="run-report-badge">
      {text.title}
    </Badge>
  );
}
