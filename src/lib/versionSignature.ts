/** מזהה של נוסח: שני טקסטים שנבדלים רק ברווחים הם אותה גרסה, בכל רשימות הגרסאות. */
export const versionSignature = (text: string): string => text.normalize('NFKC').replace(/\s+/g, ' ').trim();
