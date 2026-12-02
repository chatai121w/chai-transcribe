import { describe, expect, it } from 'vitest';
import { describeRunReport, readRunReport, unfairComparison, withRunMark, type RunReport } from './runReport';
import { engineIdentity, splitEngineLabel } from './engineDisplay';

const affected: RunReport = { status: 'affected', reasons: ['ran-on-processor'], compute_type: 'int8_float32' };
const normal: RunReport = { status: 'normal', reasons: [], compute_type: 'float16' };

describe('באילו תנאים רץ התמלול', () => {
  it('קורא דוח חדש, ומבין גם שרת ישן שמסר רק סיבה', () => {
    expect(readRunReport({ run_report: normal })).toEqual(normal);
    expect(readRunReport({ precision_downgraded: { reason: 'lower-precision' } })?.status).toBe('affected');
    expect(readRunReport({ precision_downgraded: { reason: 'something-new' } })).toBeNull();
    expect(readRunReport({ run_report: { status: 'weird' } })).toBeNull();
    expect(readRunReport(null)).toBeNull();
    expect(readRunReport({})).toBeNull();
  });

  it('כל מצב מוסבר בעברית בלבד, ועומס לבדו אינו מואשם בטקסט', () => {
    for (const status of ['normal', 'slow', 'slight', 'affected'] as const) {
      const text = describeRunReport({ status, reasons: ['smaller-batch', 'repair-failed'] })!;
      expect(`${text.title} ${text.description}`).not.toMatch(/[A-Za-z]/);
    }
    expect(describeRunReport({ status: 'slow' })!.description).toContain('הטקסט אינו מושפע');
    expect(describeRunReport(affected)!.description).toContain('על המעבד');
    expect(describeRunReport({ status: 'unknown' })).toBeNull();
    expect(describeRunReport(null)).toBeNull();
  });

  it('הסימון נשמר בשם המנוע בלי לפצל את הקבוצה שלו', () => {
    const plain = 'Local CUDA (ivrit-ai/whisper-large-v3-turbo-ct2)';
    const marked = withRunMark(plain, affected);
    expect(splitEngineLabel(marked).detail).toBe('רץ מוחלש');
    expect(engineIdentity(marked)).toEqual(engineIdentity(plain));
    expect(withRunMark(marked, affected)).toBe(marked);
    for (const status of ['normal', 'slow', 'slight', 'unknown'] as const) {
      expect(withRunMark(plain, { status })).toBe(plain);
    }
    expect(withRunMark(plain, null)).toBe(plain);
  });

  it('השוואה לא הוגנת מזוהה, והוגנת אינה מוזהרת', () => {
    expect(unfairComparison(normal, affected)).toContain('מוחלשת');
    expect(unfairComparison(normal, { ...normal, compute_type: 'int8_float16' })).toContain('דיוק חישוב שונה');
    expect(unfairComparison(normal, { ...normal, status: 'slow' })).toBeNull();
    expect(unfairComparison(normal, null)).toBeNull();
  });
});
