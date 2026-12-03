/**
 * בדיקות לבחירת התמלול השני ("עד שני") לתיקון שיעור תורה.
 */
import { describe, expect, it } from 'vitest';
import { witnessCandidates } from './secondWitness';

const MAIN = 'אמר רבי אלעזר הלכה כדברי חכמים בכל מקום ואין חולקים על זה';
const OTHER = 'אמר רבי אליעזר הלכה כדברי חכמים בכל מקום ואין חולקים על זה';
const at = (day: number) => new Date(2026, 11, day);

describe('בחירת עד שני', () => {
  it('תמלול נוסף ממנוע אחר מוצע כעד, עם שם המנוע', () => {
    const found = witnessCandidates([{ id: 'v1', text: OTHER, engineLabel: 'מהיר + לשון הקודש', timestamp: at(1) }], MAIN);
    expect(found).toEqual([{ id: 'v1', label: 'מהיר + לשון הקודש', text: OTHER }]);
  });

  it('גרסה מתוקנת או ערוכה אינה עד, גם כשנשמר לה שם המנוע', () => {
    const versions = [
      { id: 'fix', text: OTHER, engineLabel: 'מדויק', source: 'ai-fix', timestamp: at(2) },
      { id: 'hand', text: OTHER, engineLabel: 'מדויק', source: 'manual', timestamp: at(2) },
      { id: 'engine', text: OTHER, engineLabel: 'מהיר', source: 'original', timestamp: at(1) },
    ];
    expect(witnessCandidates(versions, MAIN).map((item) => item.id)).toEqual(['engine']);
  });

  it('גרסה בלי שם מנוע אינה תמלול, ולכן אינה מוצעת', () => {
    expect(witnessCandidates([{ id: 'v1', text: OTHER, engineLabel: null }, { id: 'v2', text: OTHER }], MAIN)).toEqual([]);
  });

  it('הטקסט הראשי עצמו אינו עד לעצמו, גם אם הרווחים שונים', () => {
    const same = MAIN.replace(/ /g, '  ') + '\n';
    expect(witnessCandidates([{ id: 'v1', text: same, engineLabel: 'מנוע' }], MAIN)).toEqual([]);
  });

  it('תמלול של חלק מההקלטה, או ארוך בהרבה, אינו מוצע', () => {
    const half = OTHER.split(' ').slice(0, 5).join(' ');
    const double = `${OTHER} ${OTHER}`;
    expect(witnessCandidates([
      { id: 'short', text: half, engineLabel: 'מנוע' },
      { id: 'long', text: double, engineLabel: 'מנוע' },
    ], MAIN)).toEqual([]);
  });

  it('החדש ביותר מופיע ראשון, ואותו טקסט אינו מוצע פעמיים', () => {
    const third = OTHER.replace('חכמים', 'חכם');
    const found = witnessCandidates([
      { id: 'old', text: OTHER, engineLabel: 'מנוע א', timestamp: at(1) },
      { id: 'copy', text: OTHER, engineLabel: 'מנוע א', timestamp: at(2) },
      { id: 'new', text: third, engineLabel: 'מנוע ב', timestamp: at(3) },
    ], MAIN);
    expect(found.map((item) => item.id)).toEqual(['new', 'old']);
  });

  it('בלי טקסט ראשי אין מה להציע', () => {
    expect(witnessCandidates([{ id: 'v1', text: OTHER, engineLabel: 'מנוע' }], '   ')).toEqual([]);
  });
});
