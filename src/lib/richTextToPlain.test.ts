import { describe, expect, it } from 'vitest';
import { htmlToPlain } from './richTextToPlain';

/** כמו שהעורך בונה את התצוגה מטקסט. */
const toHtml = (text: string) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/\n/g, '<br>');

describe('טקסט ממשטח עריכה עשיר', () => {
  it('הלוך ושוב: כל טקסט חוזר בדיוק כמו שהיה', () => {
    for (const text of [
      'שורה', 'א\nב', 'א\n\nב', 'א\n\n\nב', 'סוף\n', 'סוף\n\n', '\nהתחלה', 'פסקה ראשונה כאן\nפסקה שנייה כאן\n\nפסקה שלישית', 'a < b & c', '',
    ]) expect(htmlToPlain(toHtml(text))).toBe(text);
  });

  it('שורות שהדפדפן יצר באנטר', () => {
    expect(htmlToPlain('א<div>ב</div>')).toBe('א\nב');
    expect(htmlToPlain('א<div>ב</div><div>ג</div>')).toBe('א\nב\nג');
    expect(htmlToPlain('<div>א</div><div>ב</div>')).toBe('א\nב');
    expect(htmlToPlain('א<div><br></div><div>ב</div>')).toBe('א\n\nב');
    expect(htmlToPlain('<div>א<br></div><div>ב</div>')).toBe('א\nב');
    expect(htmlToPlain('א<br><div>ב</div>')).toBe('א\nב');
    expect(htmlToPlain('א<br><br><div>ב</div>')).toBe('א\n\nב');
    expect(htmlToPlain('<div>א</div>ב')).toBe('א\nב');
    expect(htmlToPlain('<div>א</div><br>ב')).toBe('א\n\nב');
  });

  it('עיצוב, רשימות ורווחים קשיחים', () => {
    expect(htmlToPlain('<b>מוד</b>גש <span>ו<i>נטוי</i></span>')).toBe('מודגש ונטוי');
    expect(htmlToPlain('לפני<ul><li>אחד</li><li>שניים</li></ul>אחרי')).toBe('לפני\nאחד\nשניים\nאחרי');
    expect(htmlToPlain('א&nbsp;ב')).toBe('א ב');
  });
});
