/**
 * בדיקות למסמך להדפסה שהדפדפן מצייר.
 */
import { describe, expect, it, vi } from 'vitest';
import { escapeHtml, openPrintWindow, printableHtmlDocument, printableTextDocument } from './printDocument';

describe('דף להדפסה מטקסט של תמלול', () => {
  it('העברית נכנסת לדף כמו שהיא, בדף מימין לשמאל', () => {
    const html = printableTextDocument({ title: 'שיעור בבא קמא', text: 'שלום עליכם רבי ומורי', dateLabel: '1.12.2026' });
    expect(html).toContain('<html dir="rtl" lang="he">');
    expect(html).toContain('<meta charset="UTF-8">');
    expect(html).toContain('<h1>שיעור בבא קמא</h1>');
    expect(html).toContain('<p>שלום עליכם רבי ומורי</p>');
    expect(html).toContain('<div class="date">1.12.2026</div>');
  });

  it('שורה ריקה מפרידה בין פסקאות, ומעבר שורה בתוך פסקה נשמר', () => {
    const html = printableTextDocument({ title: 'ת', text: 'פסקה ראשונה\nשורה שנייה\n\n\nפסקה שנייה\r\n\r\nפסקה שלישית' });
    expect(html.match(/<p>/g)).toHaveLength(3);
    expect(html).toContain('<p>פסקה ראשונה\nשורה שנייה</p>');
    expect(html).toContain('white-space:pre-wrap');
  });

  it('תווים מיוחדים בטקסט ובכותרת מנוטרלים ואינם הופכים לסימון של דף', () => {
    const html = printableTextDocument({ title: 'א <b>ב</b>', text: '<script>alert(1)</script> & "ציטוט"' });
    expect(html).not.toContain('<script>');
    expect(html).not.toContain('<b>ב</b>');
    expect(html).toContain('&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;ציטוט&quot;');
    expect(html).toContain('<h1>א &lt;b&gt;ב&lt;/b&gt;</h1>');
  });

  it('בלי כותרת ובלי תאריך הם פשוט אינם מופיעים', () => {
    const html = printableTextDocument({ title: '  ', text: 'טקסט' });
    expect(html).not.toContain('<h1>');
    expect(html).not.toContain('class="date"');
    expect(html).toContain('<title>ייצוא להדפסה</title>');
  });

  it('טקסט ריק נותן דף תקין בלי פסקאות', () => {
    const html = printableTextDocument({ title: 'ריק', text: '  \n\n ' });
    expect(html).not.toContain('<p>');
    expect(html).toContain('<h1>ריק</h1>');
  });

  it('escapeHtml מנטרל את חמשת התווים', () => {
    expect(escapeHtml(`<>&"'`)).toBe('&lt;&gt;&amp;&quot;&#39;');
  });
});

describe('דף להדפסה מתוכן מעוצב', () => {
  it('התוכן המעוצב נשאר כמו שהוא, והכותרת של הדף מנוטרלת', () => {
    const html = printableHtmlDocument('<b>מודגש</b>', 'כותרת <x>');
    expect(html).toContain('<body><b>מודגש</b></body>');
    expect(html).toContain('<title>כותרת &lt;x&gt;</title>');
  });
});

describe('פתיחת חלון ההדפסה', () => {
  it('כותב את הדף לחלון, סוגר את הכתיבה ומפעיל הדפסה', () => {
    const fake = { document: { write: vi.fn(), close: vi.fn() }, print: vi.fn() };
    const opened = openPrintWindow('<p>דף</p>', (() => fake) as unknown as typeof window.open);
    expect(opened).toBe(true);
    expect(fake.document.write).toHaveBeenCalledWith('<p>דף</p>');
    expect(fake.document.close).toHaveBeenCalled();
    expect(fake.print).toHaveBeenCalled();
  });

  it('כשהדפדפן חוסם את החלון מוחזר false, כדי שאפשר יהיה להסביר למשתמש', () => {
    expect(openPrintWindow('<p>דף</p>', (() => null) as unknown as typeof window.open)).toBe(false);
  });
});
