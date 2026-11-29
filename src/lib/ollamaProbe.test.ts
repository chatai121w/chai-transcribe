import { beforeEach, describe, expect, it, vi } from 'vitest';
import { FAILURE_REUSE_MS, ollamaCandidateUrls, probeOllama, resetOllamaProbe } from './ollamaProbe';

const BASE = 'http://localhost:11434';

const okResponse = (models: unknown[]) => ({ ok: true, json: async () => ({ models }) }) as unknown as Response;
const refuse = () => Promise.reject(new TypeError('Failed to fetch'));

describe('בדיקה משותפת של תוכנת המודלים המקומיים', () => {
  beforeEach(() => resetOllamaProbe());

  it('ארבעה רכיבים ששואלים באותו רגע שולחים בקשה אחת', async () => {
    const fetchImpl = vi.fn(async () => okResponse([{ name: 'm1' }])) as unknown as typeof fetch;
    const results = await Promise.all([1, 2, 3, 4].map(() => probeOllama(BASE, fetchImpl)));
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    for (const result of results) {
      expect(result).toEqual({ ok: true, url: BASE, models: [{ name: 'm1' }] });
    }
  });

  it('כשהתוכנה כבויה: ארבעה שואלים שולחים שתי בקשות בלבד (כתובת אחת וחלופה), לא שמונה', async () => {
    const fetchImpl = vi.fn(refuse) as unknown as typeof fetch;
    const results = await Promise.all([1, 2, 3, 4].map(() => probeOllama(BASE, fetchImpl)));
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    for (const result of results) expect(result).toEqual({ ok: false, timedOut: false });
  });

  it('כישלון טרי אינו נבדק שוב מיד, ואחרי שהתיישן נבדק מחדש', async () => {
    const fetchImpl = vi.fn(refuse) as unknown as typeof fetch;
    let clock = 1000;
    const now = () => clock;

    await probeOllama(BASE, fetchImpl, now);
    clock += FAILURE_REUSE_MS - 1;
    await probeOllama(BASE, fetchImpl, now);
    expect(fetchImpl).toHaveBeenCalledTimes(2);

    clock += 2;
    await probeOllama(BASE, fetchImpl, now);
    expect(fetchImpl).toHaveBeenCalledTimes(4);
  });

  it('הצלחה אינה נשמרת — בדיקה נוספת מביאה רשימה עדכנית', async () => {
    const fetchImpl = vi.fn()
      .mockResolvedValueOnce(okResponse([{ name: 'm1' }]))
      .mockResolvedValueOnce(okResponse([{ name: 'm1' }, { name: 'm2' }])) as unknown as typeof fetch;
    const first = await probeOllama(BASE, fetchImpl);
    const second = await probeOllama(BASE, fetchImpl);
    expect(first.ok && first.models.length).toBe(1);
    expect(second.ok && second.models.length).toBe(2);
  });

  it('אחרי כישלון, הצלחה מתקבלת ברגע שהתוכנה עולה והכישלון התיישן', async () => {
    let clock = 0;
    const fetchImpl = vi.fn()
      .mockImplementationOnce(refuse)
      .mockImplementationOnce(refuse)
      .mockResolvedValueOnce(okResponse([])) as unknown as typeof fetch;
    expect((await probeOllama(BASE, fetchImpl, () => clock)).ok).toBe(false);
    clock += FAILURE_REUSE_MS + 1;
    expect((await probeOllama(BASE, fetchImpl, () => clock)).ok).toBe(true);
  });

  it('כשהכתובת הראשית נכשלת והחלופית עונה — מחזירה את החלופית', async () => {
    const fetchImpl = vi.fn()
      .mockImplementationOnce(refuse)
      .mockResolvedValueOnce(okResponse([{ name: 'm1' }])) as unknown as typeof fetch;
    const result = await probeOllama(BASE, fetchImpl);
    expect(result).toEqual({ ok: true, url: 'http://127.0.0.1:11434', models: [{ name: 'm1' }] });
  });

  it('מסמנת שנגמר זמן ההמתנה', async () => {
    const timeout = () => Promise.reject(Object.assign(new Error('timeout'), { name: 'TimeoutError' }));
    const result = await probeOllama(BASE, vi.fn(timeout) as unknown as typeof fetch);
    expect(result).toEqual({ ok: false, timedOut: true });
  });

  it('לכתובת שאינה localhost אין חלופה', () => {
    expect(ollamaCandidateUrls('http://192.168.1.5:11434')).toEqual(['http://192.168.1.5:11434']);
    expect(ollamaCandidateUrls(BASE)).toEqual([BASE, 'http://127.0.0.1:11434']);
  });

  it('שתי כתובות שונות אינן חולקות תוצאה', async () => {
    const fetchImpl = vi.fn(refuse) as unknown as typeof fetch;
    await Promise.all([probeOllama(BASE, fetchImpl), probeOllama('http://192.168.1.5:11434', fetchImpl)]);
    expect(fetchImpl).toHaveBeenCalledTimes(3);
  });
});
