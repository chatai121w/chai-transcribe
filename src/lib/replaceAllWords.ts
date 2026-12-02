const PUNCTUATION = /[.,;:!?"'׳״()\[\]{}<>\-–—]/g;
/** הפיסוק שלפני המילה, המילה עצמה (גם עם גרשיים באמצע: רש"י), והפיסוק שאחריה. */
const WORD_PARTS = /^([.,;:!?"'׳״()[\]{}<>\-–—]*)(.*?)([.,;:!?"'׳״()[\]{}<>\-–—]*)$/su;

/** מילה בלי סימני פיסוק, להשוואה. */
export function normalizeWord(w: string) {
  return w.replace(PUNCTUATION, "").trim();
}

/** מחליף כל מופע שלם של מילה, ומשאיר את הפיסוק והרווחים שסביבו. */
export function replaceAllTextareaWordOccurrences(value: string, target: string, replacement: string) {
  const normalizedTarget = normalizeWord(target);
  if (!normalizedTarget) return { text: value, count: 0 };

  let count = 0;
  const text = value.split(/(\s+)/).map((part) => {
    if (!part || /^\s+$/.test(part) || normalizeWord(part) !== normalizedTarget) return part;
    const match = WORD_PARTS.exec(part);
    if (!match) return part;
    count += 1;
    return `${match[1]}${replacement}${match[3]}`;
  }).join("");
  return { text, count };
}
