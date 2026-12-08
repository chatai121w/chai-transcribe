import { describe, expect, it } from 'vitest';
import JSZip from 'jszip';
import { buildTranscriptDocxBlob } from './transcriptDocx';

describe('Word transcript export', () => {
  it('writes distinct RTL right-aligned paragraphs without Word heading theme', async () => {
    const blob = await buildTranscriptDocxBlob(
      'פסקה ראשונה עם פיסוק נכון.\n\nפסקה שנייה שמתחילה בנושא חדש.\n\nפסקה שלישית לסיכום.',
      'תמלול בעברית',
      '22.8.2026',
    );
    const zip = await JSZip.loadAsync(await blob.arrayBuffer());
    const xml = await zip.file('word/document.xml')!.async('string');
    expect((xml.match(/<w:p[ >]/g) || []).length).toBe(5);
    expect((xml.match(/<w:bidi\/>/g) || []).length).toBe(5);
    expect((xml.match(/<w:jc w:val="left"\/>/g) || []).length).toBe(5);
    expect((xml.match(/<w:rtl\/>/g) || []).length).toBe(5);
    expect(xml).not.toContain('w:pStyle w:val="Heading1"');
    expect(xml).toContain('w:color w:val="111111"');
    // כל קטע טקסט קובע לעצמו גופן לכל הכתבים (גם עברית), ולכן ערכת הנושא שספריית docx
    // מוסיפה מגרסה 9.9 (Calibri) אינה משנה את המראה. נבדק 07.12.2026 במעבר מ-9.6 ל-9.16.
    const runs = (xml.match(/<w:r>/g) || []).length;
    expect(runs).toBe(5);
    expect((xml.match(/<w:rFonts w:ascii="David" w:cs="David" w:eastAsia="David" w:hAnsi="David"\/>/g) || []).length).toBe(runs);
    expect(xml).not.toMatch(/asciiTheme|cstheme|themeColor/);
  });
});
