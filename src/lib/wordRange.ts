/** מיקום המילה (לפי מספרה) בתוך הטקסט. מחזיר null כשאין מילה כזאת. */
export function wordRange(text: string, wordIndex: number): { start: number; end: number } | null {
  if (wordIndex < 0) return null;
  const words = /\S+/g;
  let match: RegExpExecArray | null = null;
  for (let i = 0; i <= wordIndex; i += 1) {
    match = words.exec(text);
    if (!match) return null;
  }
  return match && { start: match.index, end: match.index + match[0].length };
}
