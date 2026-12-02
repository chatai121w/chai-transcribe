/** ספריית ההנחיות בתצוגה אחת, וצינור העיבוד עם שורת סיכום במקום תיבת טקסט כפולה (02.12.2026). */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({ edit: vi.fn() }));
vi.mock('@/utils/editTranscriptApi', () => ({ editTranscriptCloud: mocks.edit }));
vi.mock('@/hooks/useOllama', () => ({
  useOllama: () => ({ models: [], isConnected: false, editText: vi.fn() }),
  isOllamaModel: () => false,
  getOllamaModelName: (name: string) => name,
}));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => ({ user: null }) }));
vi.mock('@/integrations/supabase/client', () => ({ supabase: {} }));

import { EditPipeline } from './EditPipeline';
import { PromptLibrary } from './PromptLibrary';

beforeEach(() => {
  mocks.edit.mockReset();
  localStorage.clear();
  localStorage.setItem('custom_prompts_library', JSON.stringify([
    { id: 'custom-1', label: 'ההנחיה שלי', prompt: 'עשה משהו', category: 'אישי' },
  ]));
});

describe('ספריית ההנחיות', () => {
  it('לחיצה על השם עצמו מפעילה הנחיה שמורה', async () => {
    mocks.edit.mockResolvedValue('טקסט חדש');
    const onTextChange = vi.fn();
    render(<PromptLibrary text="טקסט" onTextChange={onTextChange} />);
    fireEvent.click(screen.getByText('ההנחיה שלי'));
    await waitFor(() => expect(onTextChange).toHaveBeenCalledWith('טקסט חדש', 'ai-custom', 'ההנחיה שלי'));
  });

  it('מחיקה אינה מפעילה את ההנחיה', async () => {
    render(<PromptLibrary text="טקסט" onTextChange={vi.fn()} />);
    fireEvent.click(screen.getByLabelText('מחק ההנחיה שלי'));
    await waitFor(() => expect(screen.queryByText('ההנחיה שלי')).toBeNull());
    expect(mocks.edit).not.toHaveBeenCalled();
  });

  it('הכול פתוח בהתחלה, קטגוריה מתקפלת, וחיפוש מגלה גם בתוך קטגוריה מקופלת', () => {
    render(<PromptLibrary text="טקסט" onTextChange={vi.fn()} />);
    expect(screen.getByText('פרוטוקול ישיבה')).toBeTruthy();
    expect(screen.getByText('תסריט')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /^עסקי/ }));
    expect(screen.queryByText('פרוטוקול ישיבה')).toBeNull();
    fireEvent.change(screen.getByPlaceholderText('חיפוש פרומפט...'), { target: { value: 'פרוטוקול ישיבה' } });
    expect(screen.getByText('פרוטוקול ישיבה')).toBeTruthy();
    expect(screen.queryByText('תסריט')).toBeNull();
  });
});

describe('סיום צינור העיבוד', () => {
  const run = async (onTextChange = vi.fn()) => {
    render(<EditPipeline text="מקור" onTextChange={onTextChange} />);
    fireEvent.click(screen.getByText('תבניות מוכנות'));
    fireEvent.click(screen.getByText('תמלול → נקודות מפתח'));
    fireEvent.click(screen.getByText(/הפעל צינור/));
    return { onTextChange, status: (await screen.findByRole('status')).textContent };
  };

  it('הצלחה: שורה אחת, בלי תיבה שמציגה שוב את הטקסט', async () => {
    mocks.edit.mockResolvedValueOnce('א').mockResolvedValueOnce('ב');
    const { onTextChange, status } = await run();
    expect(status).toContain('הצינור הסתיים. הטקסט עודכן');
    expect(onTextChange.mock.calls.map(([text]) => text)).toEqual(['ב']);
    expect(screen.queryByRole('textbox')).toBeNull();
  });

  it('עצירה באמצע אינה מוצגת כסיום', async () => {
    mocks.edit.mockResolvedValueOnce('א').mockRejectedValueOnce(new Error('נפל'));
    const { onTextChange, status } = await run();
    expect(status).toContain('נעצר אחרי 1 מתוך 2');
    expect(onTextChange.mock.calls.map(([text]) => text)).toEqual(['א']);
  });

  it('כישלון בשלב הראשון: הטקסט לא השתנה', async () => {
    mocks.edit.mockRejectedValue(new Error('נפל'));
    const { onTextChange, status } = await run();
    expect(status).toContain('הטקסט לא השתנה');
    expect(onTextChange).not.toHaveBeenCalled();
  });
});
