import { AlignmentType, Document, Packer, Paragraph, TextRun } from 'docx';
import { splitExportParagraphs } from '@/lib/transcriptFormatting';

export async function buildTranscriptDocxBlob(text: string, title: string, dateText: string): Promise<Blob> {
  const bodyParagraphs = splitExportParagraphs(text).map((paragraphText) => new Paragraph({
    children: [new TextRun({ text: paragraphText, size: 24, font: 'David', rightToLeft: true })],
    bidirectional: true,
    // יישור לימין, כמו שהעין רואה. מגרסה 9.9.0 ספריית docx עצמה הופכת ימין ושמאל בפסקה
    // מימין לשמאל, וכותבת לקובץ w:jc="left" — שוורד מציג בצד הימני. עד 9.8 היה צריך לכתוב
    // כאן LEFT. הקובץ שנוצר זהה בשתי הדרכים (נבדק 07.12.2026), והבדיקה נועלת אותו.
    alignment: AlignmentType.RIGHT,
    spacing: { after: 280, line: 360 },
  }));

  const doc = new Document({
    sections: [{
      properties: { page: { margin: { top: 900, right: 1000, bottom: 900, left: 1000 } } },
      children: [
        new Paragraph({
          children: [new TextRun({ text: title, bold: true, size: 32, font: 'David', color: '111111', rightToLeft: true })],
          bidirectional: true,
          alignment: AlignmentType.RIGHT,
          spacing: { after: 100 },
        }),
        new Paragraph({
          children: [new TextRun({ text: dateText, size: 20, color: '777777', font: 'David', rightToLeft: true })],
          bidirectional: true,
          alignment: AlignmentType.RIGHT,
          spacing: { after: 280 },
        }),
        ...bodyParagraphs,
      ],
    }],
  });
  return Packer.toBlob(doc);
}
