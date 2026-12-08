/**
 * סימון מילים מהמילון האישי בעורך התמלול.
 *
 * רק תצוגה: מחזיר איזה מילים לסמן ומה להראות במעבר עכבר. הטקסט עצמו לא משתנה.
 *  - מונח מהמילון (גם עם אות שימוש אחת לפניו: ו, ה, ב, כ, ל, מ, ש) — סימון עדין.
 *  - כתיב שגוי שרשום במילון כ"שמיעה שגויה" של מונח — סימון אחר, ובמעבר עכבר הכתיב הנכון.
 * מונח של כמה מילים ("רבי יוחנן") מסומן רק כשכל המילים מופיעות ברצף.
 */
import { normalizeVocabularyKey, type VocabularyEntry } from '@/utils/customVocabulary';

export const DICTIONARY_HIGHLIGHT_KEY = 'sync_mirror_dictionary_highlight_v1';

export const VOCABULARY_CATEGORY_LABELS: Record<string, string> = {
  tractate: 'מסכת', tanna: 'תנא', amora: 'אמורא', commentator: 'מפרש', aramaic: 'ארמית',
  rabbinic_book: 'ספר תורני', concept: 'מושג', name: 'שם', place: 'מקום', technical: 'מקצועי',
  organization: 'ארגון', other: 'אחר',
};

export interface DictionaryMatch {
  term: string;
  category: string;
  kind: 'term' | 'variant';
}

interface IndexedPhrase {
  tokens: string[];
  match: DictionaryMatch;
}

export type DictionaryIndex = Map<string, IndexedPhrase[]>;

const PREFIXES = new Set(['ו', 'ה', 'ב', 'כ', 'ל', 'מ', 'ש']);

/** מילה כפי שהיא מופיעה בתמלול ← מפתח השוואה (בלי ניקוד, פיסוק וגרשיים) */
export function wordKey(word: string): string {
  const clean = word
    .normalize('NFKC')
    .replace(/[֑-ׇ]/g, '')
    .replace(/[^\p{L}\p{N}"'׳״]/gu, '');
  return normalizeVocabularyKey(clean);
}

export function buildDictionaryIndex(entries: readonly VocabularyEntry[]): DictionaryIndex {
  const index: DictionaryIndex = new Map();
  const add = (text: string, match: DictionaryMatch) => {
    const tokens = text.split(/\s+/).map(wordKey).filter(Boolean);
    if (tokens.length === 0 || (tokens.length === 1 && tokens[0].length < 2)) return;
    const list = index.get(tokens[0]) ?? [];
    if (list.some((p) => p.tokens.join(' ') === tokens.join(' '))) return;
    list.push({ tokens, match });
    index.set(tokens[0], list);
  };
  for (const entry of entries) {
    if (entry.approvalStatus === 'rejected') continue;
    add(entry.term, { term: entry.term, category: entry.category, kind: 'term' });
  }
  // השמיעות השגויות אחרי המונחים: מילה שהיא גם מונח וגם שגיאה של מונח אחר נחשבת מונח
  for (const entry of entries) {
    if (entry.approvalStatus === 'rejected') continue;
    const termKey = entry.term.split(/\s+/).map(wordKey).join(' ');
    for (const variant of entry.variants) {
      if (variant.split(/\s+/).map(wordKey).join(' ') === termKey) continue;
      add(variant, { term: entry.term, category: entry.category, kind: 'variant' });
    }
  }
  for (const list of index.values()) list.sort((a, b) => b.tokens.length - a.tokens.length);
  return index;
}

/** לכל מספר מילה בתמלול — המונח שהיא חלק ממנו */
export function findDictionaryMatches(words: readonly string[], index: DictionaryIndex): Map<number, DictionaryMatch> {
  const found = new Map<number, DictionaryMatch>();
  if (index.size === 0) return found;
  const keys = words.map(wordKey);
  for (let i = 0; i < keys.length; i++) {
    const key = keys[i];
    if (!key) continue;
    const firstForms = [key];
    if (key.length > 2 && PREFIXES.has(key[0])) firstForms.push(key.slice(1));
    let matched: IndexedPhrase | null = null;
    for (const first of firstForms) {
      for (const phrase of index.get(first) ?? []) {
        if (phrase.tokens.every((token, k) => (k === 0 ? true : keys[i + k] === token))) {
          matched = phrase;
          break;
        }
      }
      if (matched) break;
    }
    if (!matched) continue;
    for (let k = 0; k < matched.tokens.length; k++) found.set(i + k, matched.match);
    i += matched.tokens.length - 1;
  }
  return found;
}

/** הטקסט שמוצג במעבר עכבר */
export function dictionaryMatchTitle(match: DictionaryMatch): string {
  const category = VOCABULARY_CATEGORY_LABELS[match.category] ?? 'אחר';
  return match.kind === 'variant'
    ? `במילון האישי הכתיב הנכון הוא: ${match.term} · ${category}`
    : `מהמילון האישי: ${match.term} · ${category}`;
}
