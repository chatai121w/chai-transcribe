/**
 * בדיקות לשם המנוע: התצוגה הקיימת בחלון ההשוואה, והקיבוץ החדש לפי מנוע.
 *
 * מה שנבדק בעיקר: כל הצורות של אותו מנוע מקבלות אותו מפתח, ומודלים שונים
 * בשרת המקומי לא מתערבבים.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { engineIdentity, engineSearchLabel, legacyEngineLabel, MODEL_HEBREW_NAMES, splitEngineLabel } from './engineDisplay';
import { rememberTrainedModels, TRANSCRIPTION_MODELS, trainedModels } from './transcriptionModels';

describe('splitEngineLabel מחזירה בדיוק את מה שהחלון הציג עד היום', () => {
  it('מזהה קצר הופך לשם המלא', () => {
    expect(splitEngineLabel('openai')).toEqual({ engine: 'OpenAI Whisper', model: null, detail: null });
    expect(splitEngineLabel('GROQ')).toEqual({ engine: 'Groq Whisper', model: null, detail: null });
    expect(splitEngineLabel('local-server')).toEqual({ engine: 'Local CUDA', model: null, detail: null });
    expect(splitEngineLabel('local')).toEqual({ engine: 'Whisper בדפדפן', model: null, detail: null });
  });

  it('ערך ריק מחזיר "המנוע לא נשמר"', () => {
    expect(splitEngineLabel(null)).toEqual({ engine: 'המנוע לא נשמר', model: null, detail: null });
    expect(splitEngineLabel('')).toEqual({ engine: 'המנוע לא נשמר', model: null, detail: null });
  });

  it('שם עם סוגריים מתפרק למנוע, מודל ופרטים', () => {
    expect(splitEngineLabel('Gemini (gemini-2.5-pro, מפתח אישי, חלופה)'))
      .toEqual({ engine: 'Gemini', model: 'gemini-2.5-pro', detail: 'מפתח אישי · חלופה' });
    expect(splitEngineLabel('Local CUDA (ivrit-ai/whisper-large-v3-ct2)'))
      .toEqual({ engine: 'Local CUDA', model: 'ivrit-ai/whisper-large-v3-ct2', detail: null });
  });

  it('שם לא מוכר נשאר כמו שהוא', () => {
    expect(splitEngineLabel('Something')).toEqual({ engine: 'Something', model: null, detail: null });
  });
});

describe('legacyEngineLabel מוציאה שם מנוע מגרסה', () => {
  it('מעדיפה את השדה השמור', () => {
    expect(legacyEngineLabel({ engineLabel: '  Groq  ', customPrompt: 'Gemini' })).toBe('Groq');
  });

  it('בלי שדה שמור מחלצת מנוע מוכר מטקסט ההנחיה הישן', () => {
    expect(legacyEngineLabel({ customPrompt: 'תמלול נוסף • Local CUDA (large-v3) • עוד' })).toBe('Local CUDA (large-v3)');
  });

  it('בלי שום רמז מחזירה ריק', () => {
    expect(legacyEngineLabel({ customPrompt: 'סתם טקסט' })).toBeNull();
    expect(legacyEngineLabel({})).toBeNull();
  });
});

describe('engineIdentity: אותו מנוע — אותו מפתח', () => {
  afterEach(() => rememberTrainedModels([]));

  const sameKey = (key: string, inputs: unknown[]) => {
    for (const input of inputs) expect(engineIdentity(input).key, String(input)).toBe(key);
  };

  it('כל הצורות של גרוק', () => {
    sameKey('groq', ['Groq Whisper', 'groq', 'Groq', 'Live (Groq Whisper)']);
    expect(engineIdentity('Groq').label).toBe('גרוק');
  });

  it('כל הצורות של שאר הספקים', () => {
    sameKey('openai', ['OpenAI Whisper', 'openai', 'OpenAI', 'Live (OpenAI Whisper)']);
    sameKey('google', ['Google Speech-to-Text', 'google', 'Google', 'Live (Google Speech-to-Text)']);
    sameKey('assemblyai', ['AssemblyAI', 'assemblyai', 'Live (AssemblyAI)']);
    sameKey('deepgram', ['Deepgram', 'deepgram', 'Live (Deepgram Nova-2)']);
    sameKey('gemini', ['Gemini (gemini-2.5-pro)', 'Gemini (x, Lovable AI)', 'gemini']);
    expect(engineIdentity('openai').label).toBe('אופן איי איי');
    expect(engineIdentity('google').label).toBe('גוגל');
    expect(engineIdentity('AssemblyAI').label).toBe('אסמבלי');
    expect(engineIdentity('Deepgram').label).toBe('דיפגרם');
    expect(engineIdentity('Gemini (gemini-2.5-pro)').label).toBe('ג׳מיני');
  });

  it('תמלול בדפדפן וזיהוי הדיבור של הדפדפן הם שתי קבוצות שונות', () => {
    sameKey('browser-whisper', ['Local (Browser)', 'Local Browser (Whisper)', 'local']);
    expect(engineIdentity('local').label).toBe('תמלול בדפדפן');
    expect(engineIdentity('Live (Web Speech API)')).toEqual({ key: 'browser-speech', label: 'זיהוי הדיבור של הדפדפן' });
  });

  it('שרת מקומי בלי מודל ידוע', () => {
    sameKey('local-server', ['Local CUDA', 'Local CUDA (server)', 'Local CUDA (default)', 'local-server', 'Live (CUDA Whisper)']);
    expect(engineIdentity('local-server').label).toBe('השרת המקומי');
  });

  it('בשרת המקומי כל מודל מקבל מפתח משלו', () => {
    const fast = engineIdentity('Local CUDA (ivrit-ai/whisper-large-v3-turbo-ct2)');
    const exact = engineIdentity('Local CUDA (ivrit-ai/whisper-large-v3-ct2)');
    expect(fast).toEqual({ key: 'local-server:ivrit-ai/whisper-large-v3-turbo-ct2', label: 'השרת המקומי · עברית, מהיר' });
    expect(exact).toEqual({ key: 'local-server:ivrit-ai/whisper-large-v3-ct2', label: 'השרת המקומי · עברית, מדויק' });
    expect(fast.key).not.toBe(exact.key);
    expect(engineIdentity('Local CUDA').key).not.toBe(fast.key);
  });

  it('כל המודלים שאינם בטבלה מתאחדים לקבוצה אחת בשם עברי', () => {
    const other = { key: 'local-server:other', label: 'השרת המקומי · מודל אחר' };
    expect(engineIdentity('Local CUDA (someone/custom-model)')).toEqual(other);
    // שני מודלים עם אותו סוף שם היו מקבלים פעם כותרת זהה בשתי קבוצות
    expect(engineIdentity('Local CUDA (a/custom-model)')).toEqual(other);
    expect(engineIdentity('Local CUDA (b/custom-model)')).toEqual(other);
  });

  it('המפתח והשם של מודל בשרת המקומי לא תלויים באותיות גדולות וקטנות', () => {
    const lower = engineIdentity('Local CUDA (ivrit-ai/whisper-large-v3-ct2)');
    const upper = engineIdentity('Local CUDA (IVRIT-AI/Whisper-Large-V3-CT2)');
    expect(upper).toEqual(lower);
    expect(upper.label).toBe('השרת המקומי · עברית, מדויק');
    expect(engineIdentity('Local CUDA (LoRA:Night-20261201-1215)').key).toBe('local-server:lora:night-20261201-1215');
    expect(engineIdentity('Local CUDA (Default)').key).toBe('local-server');
  });

  it('לכל מודל ברשימה הקבועה יש שם עברי קצר, והשמות ברשימה עצמה לא השתנו', () => {
    for (const model of TRANSCRIPTION_MODELS) expect(MODEL_HEBREW_NAMES[model.value], model.value).toBeTruthy();
    expect(TRANSCRIPTION_MODELS[0].label).toBe('Ivrit.ai Turbo V3');
  });

  it('מנוע מאומן: אותו מפתח לפני הטעינה מהשרת ואחריה, והשם העברי אחרי הטעינה', () => {
    const raw = 'Local CUDA (lora:night-20261201-1215)';
    const before = engineIdentity(raw);
    expect(before).toEqual({ key: 'local-server:lora:night-20261201-1215', label: 'השרת המקומי · מנוע שאומן ב-1.12.2026, 12:15' });

    rememberTrainedModels(trainedModels([{ model_id: 'lora:night-20261201-1215', label: 'מהיר + לשון הקודש', quality_gate: true }]));
    const after = engineIdentity(raw);
    expect(after.key).toBe(before.key);
    expect(after.label).toBe('השרת המקומי · מהיר + לשון הקודש');
  });

  it('שני מנועים מאומנים שלא נטענו מהשרת מקבלים שמות שונים', () => {
    const first = engineIdentity('Local CUDA (lora:night-20261201-1215)');
    const second = engineIdentity('Local CUDA (lora:night-20261130-0300)');
    expect(first.label).not.toBe(second.label);
    expect(second.label).toBe('השרת המקומי · מנוע שאומן ב-30.11.2026, 03:00');
    // מזהה בצורה אחרת: המזהה עצמו בסוגריים
    expect(engineIdentity('Local CUDA (lora:shas-v2)').label).toBe('השרת המקומי · מנוע שאומן (shas-v2)');
    expect(engineIdentity('Local CUDA (lora:night-20261399-1215)').label).toBe('השרת המקומי · מנוע שאומן (night-20261399-1215)');
  });

  it('מנוע מאומן שנטען בלי שם מהשרת לא מקבל את השם הכללי', () => {
    rememberTrainedModels(trainedModels([{ model_id: 'lora:night-20261201-1215', label: '', quality_gate: true }]));
    expect(engineIdentity('Local CUDA (lora:night-20261201-1215)').label).toBe('השרת המקומי · מנוע שאומן ב-1.12.2026, 12:15');
  });

  it('תוויות מיוחדות', () => {
    expect(engineIdentity('manual')).toEqual({ key: 'manual', label: 'נוצר בעורך' });
    sameKey('audio-cut', ['audio-cut', 'audio-cut-local']);
    expect(engineIdentity('audio-cut-local').label).toBe('קטע שמע חתוך');
    expect(engineIdentity('drive-import')).toEqual({ key: 'drive-import', label: 'יובא מהכונן בענן' });
    expect(engineIdentity('translation-source')).toEqual({ key: 'translation-source', label: 'מקור לתרגום' });
    expect(engineIdentity('translation:gemini')).toEqual({ key: 'translation', label: 'תרגום' });
  });

  it('טקסט אמת מאומת הוא קבוצה אחת, בלי קשר למנוע שמתחתיו', () => {
    sameKey('gold', ['Gold · Local CUDA (ivrit-ai/whisper-large-v3-ct2)', 'Gold · Groq']);
    expect(engineIdentity('Gold · Groq').label).toBe('טקסט אמת מאומת');
  });

  it('ערך ריק או שאינו טקסט לא מפיל את החישוב', () => {
    for (const input of ['', '   ', null, undefined, 42, {}, 'Live ()']) {
      expect(engineIdentity(input), String(input)).toEqual({ key: 'unknown', label: 'המנוע לא נשמר' });
    }
  });

  it('כל מנוע שלא זוהה: קבוצה אחת בשם עברי', () => {
    expect(engineIdentity('  Whisper X  ')).toEqual({ key: 'other', label: 'מנוע אחר' });
    sameKey('other', ['Whisper X', 'WHISPER X', 'Something', 'Live (Mystery)']);
  });

  it('כותרות הקבוצות לערכים שנשמרים בפועל', () => {
    const labels = [
      'Gemini (gemini-flash-latest)',
      'Local (Browser)',
      'Local CUDA (ivrit-ai/whisper-large-v3-ct2)',
      'Local CUDA (ivrit-ai/whisper-large-v3-turbo-ct2)',
      'Local CUDA (large-v3-turbo)',
      'Local CUDA (lora:night-20261201-1215)',
      'audio-cut',
      'manual',
    ].map((raw) => engineIdentity(raw).label);
    expect(labels).toEqual([
      'ג׳מיני',
      'תמלול בדפדפן',
      'השרת המקומי · עברית, מדויק',
      'השרת המקומי · עברית, מהיר',
      'השרת המקומי · כל השפות, מהיר',
      'השרת המקומי · מנוע שאומן ב-1.12.2026, 12:15',
      'קטע שמע חתוך',
      'נוצר בעורך',
    ]);
    // אין כותרת באנגלית
    for (const label of labels) expect(label).not.toMatch(/[A-Za-z]/);
  });
});

describe('engineSearchLabel: שם לחיפוש רק כשנשמר מנוע', () => {
  it('מנוע חסר לא מוסיף טקסט לחיפוש', () => {
    for (const input of ['', '  ', null, undefined, 'Live ()']) expect(engineSearchLabel(input), String(input)).toBeNull();
  });

  it('מנוע שנשמר מחזיר את השם העברי', () => {
    expect(engineSearchLabel('groq')).toBe('גרוק');
    expect(engineSearchLabel('Local CUDA (ivrit-ai/whisper-large-v3-ct2)')).toBe('השרת המקומי · עברית, מדויק');
  });

  it('כיתוב שהחלון ממציא למנוע או למודל שלא זוהו אינו נכנס לחיפוש', () => {
    // אחרת חיפוש של "אחר" או "מודל" היה מוצא הקלטות שהמילה אינה בנתונים שלהן
    expect(engineSearchLabel('Whatever')).toBeNull();
    expect(engineSearchLabel('Local CUDA (whisper-tiny)')).toBeNull();
  });
});
