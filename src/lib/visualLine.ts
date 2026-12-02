/**
 * כל המילים שמוצגות באותה שורה על המסך עם המילה הנתונה, לפי הגובה שלהן.
 * הסריקה עוצרת במילה הראשונה שבשורה אחרת, ולכן אינה תלויה באורך התמלול.
 */
export function wordsOnSameVisualLine(word: HTMLElement): HTMLElement[] {
  const top = word.offsetTop;
  // סובלנות של חצי גובה: סימון עוגן או מסגרת מזיזים מילה בפיקסל או שניים
  const tolerance = Math.max(1, word.offsetHeight / 2);
  const onLine = (el: Element | null): el is HTMLElement =>
    el instanceof HTMLElement && el.dataset.wordIndex !== undefined && Math.abs(el.offsetTop - top) < tolerance;
  const found = [word];
  for (let el = word.previousElementSibling; onLine(el); el = el.previousElementSibling) found.unshift(el);
  for (let el = word.nextElementSibling; onLine(el); el = el.nextElementSibling) found.push(el);
  return found;
}
