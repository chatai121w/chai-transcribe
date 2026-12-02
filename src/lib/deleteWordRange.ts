/**
 * מחיקת מילה מסומנת מתוך אזור עריכה חופשי, יחד עם רווח אחד שלידה.
 *
 * התקלה שזה פותר (נמצאה במיפוי העורך, 01.12.2026): בעורך הקלאסי, "מחק מילה" בתפריט
 * הלחיצה הימנית לא מחק. התפריט שולח סימן פנימי שפירושו "למחוק", והעורך הקלאסי לא
 * הכיר אותו — ולכן כתב את הסימן עצמו בתוך הטקסט של המשתמש, במקום המילה.
 */

/** הסימן שהתפריט שולח כשהמשתמש בוחר "מחק מילה". */
export const DELETE_WORD_MARK = "__DELETE__";

export function isDeleteRequest(value: string): boolean {
  return value.trim() === DELETE_WORD_MARK;
}

const SPACE = /[ \u00a0]/;

/**
 * מוחק את תוכן הטווח. אם המילה מוקפת ברווחים, יורד איתה רווח אחד (זה שאחריה, ואם אין —
 * זה שלפניה), כדי שלא יישארו שני רווחים רצופים. מעבר שורה אינו נמחק לעולם.
 */
export function deleteWordRange(range: Range): void {
  const end = range.endContainer;
  const start = range.startContainer;
  const isText = (node: Node) => node.nodeType === 3;
  if (isText(end) && SPACE.test((end.textContent || "").charAt(range.endOffset))) {
    range.setEnd(end, range.endOffset + 1);
  } else if (isText(start) && range.startOffset > 0 && SPACE.test((start.textContent || "").charAt(range.startOffset - 1))) {
    range.setStart(start, range.startOffset - 1);
  }
  const parent = range.startContainer.parentNode;
  range.deleteContents();
  parent?.normalize();
}
