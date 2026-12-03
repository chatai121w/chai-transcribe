import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

vi.mock('@/hooks/use-toast', () => ({ toast: vi.fn() }));

import { AbbreviationsDialog } from './AbbreviationsDialog';

const TEXT = 'כל שכן שאפשר, ואחר כך אמר רבי, וכל שכן זה.';

describe('חלון ראשי תיבות', () => {
  it('מציג את הצירופים, ומחיל רק את מה שסומן, כגרסה חדשה', async () => {
    const onResult = vi.fn();
    render(<AbbreviationsDialog text={TEXT} onResult={onResult} />);

    await userEvent.click(screen.getByRole('button', { name: /ראשי תיבות/ }));
    expect(screen.getByText('2 פעמים')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'החל על 0 הופעות' })).toHaveProperty('disabled', true);

    await userEvent.click(screen.getByRole('checkbox', { name: 'כל שכן' }));
    await userEvent.click(screen.getByRole('button', { name: 'החל על 2 הופעות' }));

    expect(onResult).toHaveBeenCalledWith('כ״ש שאפשר, ואחר כך אמר רבי, וכ״ש זה.', 'ראשי תיבות (2 הופעות)');
  });

  it('כשאין מה לקצר — אומר זאת, ואין מה להחיל', async () => {
    render(<AbbreviationsDialog text="אמר רבי יוחנן" onResult={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: /ראשי תיבות/ }));
    expect(screen.getByText('לא נמצאו צירופים שאפשר לקצר.')).toBeTruthy();
  });
});
