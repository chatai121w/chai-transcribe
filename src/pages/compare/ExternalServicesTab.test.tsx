import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ComparisonRow, ExternalOverview } from '@/lib/externalServices';

const fetchExternalOverview = vi.fn();
const importExternalTranscript = vi.fn();

vi.mock('@/lib/externalServices', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/externalServices')>();
  return {
    ...actual,
    fetchExternalOverview: () => fetchExternalOverview(),
    importExternalTranscript: (...args: unknown[]) => importExternalTranscript(...args),
    saveExternalService: vi.fn(),
    lessonAudioUrl: (id: string) => `http://127.0.0.1:3000/external/audio/${id}`,
  };
});
vi.mock('@/hooks/use-toast', () => ({ toast: vi.fn() }));
vi.mock('@/components/ui/select', () => ({
  Select: ({ value, onValueChange, children }: { value: string; onValueChange: (v: string) => void; children: React.ReactNode }) => (
    <select value={value} onChange={(event) => onValueChange(event.target.value)} data-testid="select">{children}</select>
  ),
  SelectTrigger: () => null,
  SelectValue: () => null,
  SelectContent: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  SelectItem: ({ value, children, disabled }: { value: string; children: React.ReactNode; disabled?: boolean }) => (
    <option value={value} disabled={disabled}>{children}</option>
  ),
}));

import ExternalServicesTab from './ExternalServicesTab';
import { combinedScore } from '@/lib/externalServices';

const score = (correct: number, words: number) => ({
  words, correct, percent: Math.round((10000 * correct) / words) / 100, lenient_percent: 100 * correct / words,
  substitutions: 0, deletions: 0, insertions: words - correct,
});

const OVERVIEW: ExternalOverview = {
  services: [{ id: 'milai', name: 'מילאי', url: 'https://milai.co.il', free: '35 דקות חינם', price: '', notes: '' }],
  lessons: [
    { id: 'a', fixed: true, label: 'הגייה אשכנזית, 13 דקות', has_audio: true, gold: false },
    { id: 'b', fixed: true, label: 'הגייה ישראלית, 18 דקות', has_audio: true, gold: false },
  ],
  fixed_lessons: { a: 'הגייה אשכנזית, 13 דקות', b: 'הגייה ישראלית, 18 דקות' },
  rows: [
    { kind: 'service', id: 'milai', name: 'מילאי', lessons: { a: { dataset: score(80, 100) }, b: { dataset: score(97, 100) } } },
    { kind: 'ours', id: 'fix', name: 'התיקון שלנו', lessons: { a: { dataset: score(94, 100) }, b: { dataset: score(98, 100) } } },
  ],
  best: {},
};

beforeEach(() => {
  fetchExternalOverview.mockReset();
  importExternalTranscript.mockReset();
});

describe('לשונית שירותים חיצוניים', () => {
  it('ציון משולב הוא סך המילים הנכונות חלקי סך המילים', () => {
    const row: ComparisonRow = { kind: 'ours', id: 'x', name: 'x', lessons: { a: { dataset: score(50, 100) }, b: { dataset: score(300, 300) } } };
    expect(combinedScore(row, ['a', 'b'], 'dataset')?.percent).toBe(87.5);
    expect(combinedScore(row, ['a', 'b', 'c'], 'dataset')?.complete).toBe(false);
    expect(combinedScore(row, ['a'], 'gold')).toBeNull();
  });

  it('מציגה טבלה ממוינת מהטוב לחלש, עם הורדת שיעורי המבחן', async () => {
    fetchExternalOverview.mockResolvedValue(OVERVIEW);
    render(<ExternalServicesTab />);
    await waitFor(() => expect(screen.getByText('התיקון שלנו')).toBeTruthy());
    const rows = screen.getAllByRole('row').map((row) => row.textContent || '');
    expect(rows[1]).toContain('התיקון שלנו');
    expect(rows[2]).toContain('מילאי');
    expect(screen.getByRole('link', { name: /הגייה אשכנזית/ }).getAttribute('href')).toContain('/external/audio/a');
  });

  it('ייבוא תמלול שולח את השירות, השיעור והטקסט, ומרענן', async () => {
    fetchExternalOverview.mockResolvedValue(OVERVIEW);
    importExternalTranscript.mockResolvedValue({ scores: { dataset: score(90, 100) }, previous_record: null, below_record: false });
    render(<ExternalServicesTab />);
    await userEvent.click(await screen.findByRole('button', { name: /ייבוא תמלול של השירות/ }));
    await userEvent.type(screen.getByLabelText('הטקסט שהשירות החזיר'), 'אמר רבי');
    await userEvent.click(screen.getByRole('button', { name: /מדוד/ }));
    await waitFor(() => expect(importExternalTranscript).toHaveBeenCalledWith('milai', 'a', { text: 'אמר רבי' }));
    expect(fetchExternalOverview).toHaveBeenCalledTimes(2);
  });

  it('תשובה במבנה לא צפוי מהשרת לא מפילה את הדף', async () => {
    fetchExternalOverview.mockResolvedValue({ services: [], lessons: { a: 'x' }, rows: [] });
    render(<ExternalServicesTab />);
    expect(await screen.findByText(/הפעל אותו מחדש/)).toBeTruthy();
  });
});
