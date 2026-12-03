import { describe, expect, it } from 'vitest';
import { pickWitnessModels } from '@/lib/maxAccuracy';

describe('דיוק מרבי: בחירת המנועים הנוספים', () => {
  it('כשהטקסט מהמנוע המאומן המומלץ: המדויק ומנוע מאומן אחר', () => {
    expect(pickWitnessModels('Local CUDA (lora:night-20261201-1215)', ['lora:night-20261201-0221', 'lora:night-20261201-1215']))
      .toEqual(['ivrit-ai/whisper-large-v3-ct2', 'lora:night-20261201-0221']);
  });

  it('כשהטקסט מהמנוע המדויק: לא בוחרים אותו שוב', () => {
    expect(pickWitnessModels('Local CUDA (ivrit-ai/whisper-large-v3-ct2)', []))
      .toEqual(['ivrit-ai/whisper-large-v3-turbo-ct2']);
  });

  it('בלי מנוע ידוע ובלי מאומנים: המדויק והמהיר', () => {
    expect(pickWitnessModels(null, [])).toEqual(['ivrit-ai/whisper-large-v3-ct2', 'ivrit-ai/whisper-large-v3-turbo-ct2']);
  });
});
