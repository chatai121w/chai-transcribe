/**
 * הטקסט של משטח עריכה עשיר, עם מעברי השורה שלו.
 *
 * עד 02.12.2026 הטקסט נקרא מאלמנט שאינו על המסך, ושם הדפדפן מתעלם ממעברי שורה ומפסקאות.
 * לכן תו אחד שהוקלד בעריכה החופשית מחק את כל חלוקת הפסקאות והדביק את המילים שבגבולות.
 *
 * שורה חדשה נוצרת ממעבר שורה, ומכל גוש (כך הדפדפן בונה שורה אחרי אנטר). מעבר שורה בסוף גוש
 * הוא רק מה שמחזיק אותו פתוח, ואינו שורה נוספת.
 */
const BLOCKS = new Set(['DIV', 'P', 'LI', 'UL', 'OL', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'BLOCKQUOTE', 'PRE', 'SECTION', 'ARTICLE']);

export function richTextToPlain(root: Node): string {
  let out = '';
  /** יש כבר תוכן (גם שורה ריקה), ולכן גוש חדש מתחיל שורה חדשה. */
  let started = false;
  /** הדבר האחרון שנכתב הוא מעבר שורה, ולכן גוש חדש אינו צריך עוד אחד. */
  let afterBreak = false;
  /** נסגר גוש, ומה שיבוא אחריו מתחיל שורה חדשה. */
  let afterBlock = false;

  const startLineIfNeeded = () => {
    if (afterBlock) out += '\n';
    afterBlock = false;
  };

  const walk = (parent: Node) => {
    parent.childNodes.forEach((node) => {
      if (node.nodeType === Node.TEXT_NODE) {
        const value = (node.nodeValue ?? '').replace(/\u00a0/g, ' ');
        if (!value) return;
        startLineIfNeeded();
        out += value;
        started = true;
        afterBreak = false;
        return;
      }
      if (!(node instanceof Element)) return;
      if (node.tagName === 'BR') {
        startLineIfNeeded();
        started = true;
        const holdsBlockOpen = parent !== root && BLOCKS.has((parent as Element).tagName) && parent.lastChild === node;
        if (holdsBlockOpen) afterBreak = false;
        else { out += '\n'; afterBreak = true; }
        return;
      }
      if (!BLOCKS.has(node.tagName)) { walk(node); return; }
      if (started && (afterBlock || !afterBreak)) out += '\n';
      afterBlock = false;
      afterBreak = false;
      const before = out.length;
      const nested = Array.from(node.childNodes).some((child) => child instanceof Element && BLOCKS.has(child.tagName));
      // גוש שמכיל גושים אינו שורה בעצמו; השורות הן הגושים שבתוכו
      if (nested && out.length === before) started = false;
      walk(node);
      started = true;
      afterBlock = true;
    });
  };
  walk(root);
  return out;
}

/** אותו דבר, ממחרוזת. האלמנט אינו נכנס לדף, ושום דבר בו אינו רץ. */
export function htmlToPlain(html: string): string {
  return richTextToPlain(new DOMParser().parseFromString(html, 'text/html').body);
}
