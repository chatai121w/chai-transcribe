import { describe, expect, it } from 'vitest';
import { activeOverrides, isStrayOverride, type DesignOverride } from './designOverrides';

const rule = (selector: string, extra: Partial<DesignOverride> = {}): DesignOverride => ({
  id: selector, scope: 'element', selector, css: { color: '#e2e2e2' }, createdAt: 1, ...extra,
});

describe('כללי עיצוב ישנים שנקבעו לפי מיקום בלבד', () => {
  it('כלל מיקום בלי שיוך לדף כבוי, גם כשהוא מתחיל בשורש האתר', () => {
    expect(isStrayOverride(rule('div:nth-child(2) > div:nth-child(1) > section:nth-child(4)'))).toBe(true);
    expect(isStrayOverride(rule('#root > div:nth-child(7) > div:nth-child(2)'))).toBe(true);
  });

  it('כלל שקשור לדף, לרכיב מזוהה או לסוג רכיב נשאר', () => {
    expect(isStrayOverride(rule('html[data-page="editor"] div:nth-child(2) > div:nth-child(1)'))).toBe(false);
    expect(isStrayOverride(rule('#save-button'))).toBe(false);
    expect(isStrayOverride(rule('[data-testid="x"] > div:nth-child(2)'))).toBe(false);
    expect(isStrayOverride(rule('div.rounded-lg.border', { scope: 'class' }))).toBe(false);
  });

  it('כלל שהמשתמש החזיר חל שוב', () => {
    const kept = rule('div:nth-child(2) > div:nth-child(1)', { keep: true });
    expect(isStrayOverride(kept)).toBe(false);
    expect(activeOverrides([kept, rule('div:nth-child(3)')]).map((o) => o.id)).toEqual([kept.id]);
  });
});
