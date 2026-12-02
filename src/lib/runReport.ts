/**
 * באילו תנאים רץ התמלול — כדי שתוצאה חלשה מעומס לא תיזקף לחובת המנוע.
 *
 * עומס לבדו מאט ואינו משנה את הטקסט. התוצאה משתנה רק כשהשרת נאלץ להחליש את
 * עצמו: לרוץ על המעבד, בדיוק נמוך מהמבוקש, או לוותר על שלב שנכשל. השרת מדווח
 * (server/engine_report.py), וכאן הדיווח הופך לטקסט שרואים ולסימון שנשמר.
 */
export interface RunReport {
  status: 'normal' | 'slow' | 'slight' | 'affected' | 'unknown';
  reasons?: string[];
  busy?: boolean;
  device?: string | null;
  compute_type?: string | null;
  requested_compute_type?: string | null;
  batch_size?: number | null;
  free_ram_mb?: number;
  cpu_percent?: number;
}

/** נכנס לשם המנוע שנשמר עם התמלול, ולכן נראה בכל רשימה ובכל השוואה. */
export const RUN_AFFECTED_MARK = 'רץ מוחלש';

const REASONS: Record<string, string> = {
  'ran-on-processor': 'לא היה מקום בכרטיס המסך, והתמלול רץ על המעבד',
  'lower-precision': 'לא היה מקום בכרטיס המסך, והתמלול רץ בדיוק חישוב נמוך מהמבוקש',
  'repair-failed': 'השלמת הדיבור החסר נכשלה, ולכן ייתכן שחסרים קטעים',
  'speakers-fallback': 'מנוע הדוברים נכשל, והחלוקה נעשתה בשיטה פשוטה יותר',
  'smaller-batch': 'כמעט לא היה מקום בכרטיס המסך, והעיבוד נעשה במנות קטנות',
};

const STATUSES: RunReport['status'][] = ['normal', 'slow', 'slight', 'affected', 'unknown'];

/** קורא דוח מאירוע של השרת או מהגדרות שנשמרו. שרת ישן שלח רק את הסיבה. */
export function readRunReport(source: unknown): RunReport | null {
  if (!source || typeof source !== 'object') return null;
  const value = source as { run_report?: unknown; precision_downgraded?: { reason?: string } | null };
  const report = value.run_report as RunReport | undefined;
  if (report && STATUSES.includes(report.status)) return report;
  const reason = value.precision_downgraded?.reason;
  return reason && REASONS[reason] ? { status: 'affected', reasons: [reason] } : null;
}

export function isRunAffected(report?: RunReport | null): boolean {
  return report?.status === 'affected';
}

export interface RunReportText {
  tone: 'ok' | 'info' | 'warn';
  title: string;
  description: string;
}

export function describeRunReport(report?: RunReport | null): RunReportText | null {
  if (!report || report.status === 'unknown') return null;
  const why = (report.reasons ?? []).map((reason) => REASONS[reason]).filter(Boolean).join('. ');
  if (report.status === 'affected') {
    return {
      tone: 'warn',
      title: 'התמלול רץ מוחלש',
      description: `${why ? `${why}. ` : ''}אין לשפוט לפיו את המנוע. לתוצאה הרגילה: לסגור תוכנות כבדות ולתמלל שוב.`,
    };
  }
  if (report.status === 'slight') {
    return {
      tone: 'info',
      title: 'השפעה זעירה של עומס',
      description: `${why ? `${why}. ` : ''}נמדד: פחות מחצי אחוז מהמילים משתנה.`,
    };
  }
  if (report.status === 'slow') {
    return { tone: 'info', title: 'רץ תחת עומס', description: 'המחשב היה עמוס ולכן התמלול איטי. הטקסט אינו מושפע.' };
  }
  return { tone: 'ok', title: 'רץ במצב תקין', description: 'התמלול רץ כרגיל, בלי השפעה של עומס.' };
}

/** "Local CUDA (מודל)" → "Local CUDA (מודל, רץ מוחלש)". המודל נשאר ראשון, ולכן הקיבוץ אינו משתנה. */
export function withRunMark(engineLabel: string, report?: RunReport | null): string {
  if (!isRunAffected(report) || engineLabel.includes(RUN_AFFECTED_MARK)) return engineLabel;
  return engineLabel.endsWith(')')
    ? `${engineLabel.slice(0, -1)}, ${RUN_AFFECTED_MARK})`
    : `${engineLabel} (${RUN_AFFECTED_MARK})`;
}

/** למה אין להשוות שתי הרצות זו לזו, או null כשההשוואה הוגנת. */
export function unfairComparison(a?: RunReport | null, b?: RunReport | null): string | null {
  if (isRunAffected(a) || isRunAffected(b)) {
    return 'לפחות אחת ההרצות רצה מוחלשת. ההפרש אינו מעיד על המנוע.';
  }
  if (a?.compute_type && b?.compute_type && a.compute_type !== b.compute_type) {
    return 'שתי ההרצות רצו בדיוק חישוב שונה. חלק מההפרש נובע מכך ולא מהמנוע.';
  }
  return null;
}
