import { test as base, type APIRequestContext, type Page, type Route } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

// ─── Supabase API mock helpers ───────────────────────────────────────────────

/**
 * כתובת הענן שהאתר מדבר איתה, מאותו מקום שממנו האתר קורא אותה (.env.local ואז .env).
 * עד 08.12.2026 הכתובת הייתה קבועה כאן. לאבבל העביר את האתר לכתובת אחרת, והבדיקות
 * הפסיקו לתפוס את הבקשות — ונכשלו כל בדיקות ההתחברות והנתונים.
 */
function supabaseUrl(): string {
  if (process.env.VITE_SUPABASE_URL) return process.env.VITE_SUPABASE_URL;
  for (const file of ['.env.local', '.env']) {
    try {
      const match = readFileSync(resolve(process.cwd(), file), 'utf8').match(/^VITE_SUPABASE_URL\s*=\s*"?([^"\r\n]+)"?/m);
      if (match) return match[1].trim();
    } catch { /* אין קובץ כזה */ }
  }
  return 'https://pycryoyipkymaqorgpjy.supabase.co';
}

export const SUPABASE_HOST = new URL(supabaseUrl()).host;
/** המפתח שבו ספריית ההתחברות שומרת את ההתחברות: sb-<החלק הראשון של שם השרת>-auth-token */
export const SUPABASE_AUTH_STORAGE_KEY = `sb-${SUPABASE_HOST.split('.')[0]}-auth-token`;

/** Fake user returned by auth mocks */
export const MOCK_USER = {
  id: 'test-user-00000000-0000-0000-0000-000000000001',
  email: 'test@example.com',
  app_metadata: { provider: 'email' },
  user_metadata: { full_name: 'Test User' },
  aud: 'authenticated',
  created_at: new Date().toISOString(),
};

export const MOCK_SESSION = {
  access_token: 'mock-access-token',
  refresh_token: 'mock-refresh-token',
  expires_in: 3600,
  expires_at: Math.floor(Date.now() / 1000) + 3600,
  token_type: 'bearer',
  user: MOCK_USER,
};

/** Sample transcript records */
export const MOCK_TRANSCRIPTS = [
  {
    id: 'tr-001',
    user_id: MOCK_USER.id,
    text: 'זהו טקסט לדוגמה של תמלול ראשון',
    engine: 'groq',
    language: 'he',
    title: 'תמלול בדיקה 1',
    created_at: new Date(Date.now() - 86400000).toISOString(),
    tags: ['בדיקה'],
    audio_file_path: null,
    folder_id: null,
    word_timings: null,
    duration: 30,
    model: 'whisper-large-v3',
    processing_time: 2.5,
  },
  {
    id: 'tr-002',
    user_id: MOCK_USER.id,
    text: 'תמלול שני לבדיקת המערכת',
    engine: 'openai',
    language: 'he',
    title: 'תמלול בדיקה 2',
    created_at: new Date().toISOString(),
    tags: [],
    audio_file_path: 'test-audio.webm',
    folder_id: null,
    word_timings: null,
    duration: 15,
    model: 'whisper-1',
    processing_time: 1.8,
  },
];

/**
 * Intercept all Supabase REST/Auth requests and return mock data.
 * Call in beforeEach or test setup to avoid real network calls.
 */
export async function mockSupabase(page: Page, options?: {
  authenticated?: boolean;
  transcripts?: typeof MOCK_TRANSCRIPTS;
  apiKeys?: Record<string, string>;
  isAdmin?: boolean;
}) {
  // גם בדיקות שמייבאות את test ישירות עוברות כאן, ולכן המגן מופעל גם מכאן
  await shieldRealServer(page);
  const {
    authenticated = true,
    transcripts = MOCK_TRANSCRIPTS,
    apiKeys = {},
    isAdmin = false,
  } = options ?? {};

  // ── Auth: ALL auth endpoints ──
  await page.route(`**/${SUPABASE_HOST}/auth/v1/**`, async (route) => {
    const url = route.request().url();
    const method = route.request().method();

    // Token refresh / sign in
    if (url.includes('/token')) {
      if (!authenticated) {
        return route.fulfill({ status: 401, json: { error: 'invalid_grant', error_description: 'Invalid login credentials' } });
      }
      return route.fulfill({ status: 200, json: MOCK_SESSION });
    }

    // Get user
    if (url.includes('/user')) {
      if (!authenticated) {
        return route.fulfill({ status: 401, json: { error: 'not_authenticated' } });
      }
      return route.fulfill({ status: 200, json: MOCK_USER });
    }

    // Sign up
    if (url.includes('/signup')) {
      return route.fulfill({ status: 200, json: { user: MOCK_USER, session: MOCK_SESSION } });
    }

    // Logout
    if (url.includes('/logout')) {
      return route.fulfill({ status: 200, json: {} });
    }

    // Catch-all for other auth endpoints
    return route.fulfill({ status: 200, json: {} });
  });

  // ── REST: ALL database endpoints ──
  await page.route(`**/${SUPABASE_HOST}/rest/v1/**`, async (route) => {
    const url = route.request().url();
    const method = route.request().method();

    // transcripts
    if (url.includes('/transcripts')) {
      if (method === 'GET') return route.fulfill({ status: 200, json: transcripts });
      if (method === 'POST') {
        const body = route.request().postDataJSON();
        const now = new Date().toISOString();
        const inserted = { ...body, id: 'tr-new-' + Date.now(), created_at: now, updated_at: now };
        const expectsSingle = route.request().headers()['accept']?.includes('application/vnd.pgrst.object+json');
        return route.fulfill({ status: 201, json: expectsSingle ? inserted : [inserted] });
      }
      if (method === 'DELETE') return route.fulfill({ status: 200, json: [] });
      if (method === 'PATCH') return route.fulfill({ status: 200, json: [transcripts[0]] });
    }

    // user_api_keys
    if (url.includes('/user_api_keys')) {
      if (method === 'GET') {
        const keys = Object.entries(apiKeys).map(([provider, key]) => ({
          id: `key-${provider}`,
          user_id: MOCK_USER.id,
          provider,
          api_key: key,
        }));
        return route.fulfill({ status: 200, json: keys });
      }
      if (method === 'POST' || method === 'PATCH') {
        return route.fulfill({ status: 200, json: [{}] });
      }
    }

    // user_roles (admin check)
    if (url.includes('/user_roles')) {
      if (isAdmin) {
        return route.fulfill({ status: 200, json: [{ user_id: MOCK_USER.id, role: 'admin' }] });
      }
      return route.fulfill({ status: 200, json: [] });
    }

    // profiles
    if (url.includes('/profiles')) {
      return route.fulfill({
        status: 200,
        json: [{ id: MOCK_USER.id, full_name: 'Test User', avatar_url: null }],
      });
    }

    // transcription_jobs
    if (url.includes('/transcription_jobs')) {
      if (method === 'GET') return route.fulfill({ status: 200, json: [] });
      if (method === 'POST') return route.fulfill({ status: 201, json: [{ id: 'job-001', status: 'pending' }] });
      return route.fulfill({ status: 200, json: [] });
    }

    // Catch-all for any other REST endpoint
    return route.fulfill({ status: 200, json: [] });
  });

  // ── Storage: permanent-audio ──
  await page.route(`**/${SUPABASE_HOST}/storage/v1/**`, async (route) => {
    const url = route.request().url();
    if (url.includes('/storage/v1/object/sign/permanent-audio/')) {
      return route.fulfill({
        status: 200,
        json: { signedURL: '/object/public/permanent-audio/mock-audio.wav?token=test' },
      });
    }
    if (url.includes('/storage/v1/object/public/permanent-audio/')) {
      return route.fulfill({
        status: 200,
        contentType: 'audio/wav',
        headers: {
          'Access-Control-Allow-Origin': '*',
          'Content-Length': String('RIFF-existing-cloud-audio'.length),
        },
        body: 'RIFF-existing-cloud-audio',
      });
    }
    return route.fulfill({ status: 200, json: { Key: 'test-audio.webm' } });
  });

  // ── Realtime: block WebSocket upgrade noise ──
  await page.route(`**/${SUPABASE_HOST}/realtime/**`, async (route) => {
    return route.abort('connectionrefused');
  });

  // ── Lovable auth (cloud-auth-js) ──
  await page.route('**/lovable.dev/**', async (route) => {
    return route.fulfill({ status: 200, json: {} });
  });
}

/**
 * Inject a fake authenticated session into localStorage before navigation.
 * This bypasses the login flow entirely.
 */
export async function injectAuthSession(page: Page) {
  await page.addInitScript((storageKey) => {
    const session = {
      access_token: 'mock-access-token',
      refresh_token: 'mock-refresh-token',
      expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600,
      token_type: 'bearer',
      user: {
        id: 'test-user-00000000-0000-0000-0000-000000000001',
        email: 'test@example.com',
        app_metadata: { provider: 'email' },
        user_metadata: { full_name: 'Test User' },
        aud: 'authenticated',
        created_at: new Date().toISOString(),
      },
    };
    localStorage.setItem(storageKey, JSON.stringify(session));

    /**
     * מדריך הפתיחה נפתח כחלון מעל הדף בכניסה ראשונה לכל לשונית,
     * והוא חוסם כל לחיצה מתחתיו. משתמש אמיתי סוגר אותו פעם אחת
     * ולא רואה אותו שוב; בבדיקה כל הרצה היא כניסה ראשונה, ולכן
     * הוא הפיל בדיקות שאינן קשורות אליו בכלל. מכובה כאן, במקום
     * אחד, לכל הבדיקות.
     */
    localStorage.setItem('tabGuide.disabledAll', '1');
  }, SUPABASE_AUTH_STORAGE_KEY);
}

/**
 * Mock the local CUDA whisper server health endpoint.
 */
export async function mockLocalServer(page: Page, options?: {
  connected?: boolean;
  model?: string;
  /**
   * זמני מילים שהתמלול המדומה יחזיר. ברירת המחדל ריקה, כמו עד כה,
   * כדי שבדיקות קיימות לא ישתנו. בדיקה שבוחנת חיתוך לפי טקסט חייבת
   * לספק זמנים אמיתיים — בלעדיהם אין מה לסמן.
   */
  wordTimings?: Array<{ word: string; start: number; end: number; probability?: number }>;
  text?: string;
  durationSec?: number;
  /**
   * תמלול שמגיע בשלבים, עם שהייה בין שלב לשלב.
   *
   * ברירת המחדל שולחת את הכול בבת אחת — מהיר, ומתאים לרוב הבדיקות.
   * בדיקה שבוחנת את מד ההתקדמות חייבת את השלבים, אחרת אין מה לראות:
   * הכול קופץ מאפס למאה באותו רגע.
   */
  stagedProgress?: boolean;
  /** השהיה בין שלב לשלב, באלפיות שנייה. */
  stageDelayMs?: number;
  /** דוח על דיבור שהשרת השלים, כפי שהשרת האמיתי מצרף לאירוע הסיום. */
  repair?: Record<string, number>;
  /** באילו תנאים רץ התמלול, כפי שהשרת האמיתי מצרף לאירוע הסיום. */
  runReport?: Record<string, unknown>;
  /** נקרא עם גוף הבקשה שהאתר שלח לתמלול. */
  onTranscribeRequest?: (body: string) => void;
}) {
  const {
    connected = false,
    model = 'ivrit-ai/whisper-large-v3-turbo',
    wordTimings = [],
    text = 'טקסט תמלול מוק',
    durationSec = 5,
    stagedProgress = false,
    stageDelayMs = 400,
    repair,
    runReport,
    onTranscribeRequest,
  } = options ?? {};

  // רשימת המנועים המאומנים: ריקה, כדי שהבדיקה לא תקבל את המנוע המומלץ של המחשב האמיתי
  for (const pattern of ['**/localhost:3000/training/models', '**/whisper/training/models']) {
    await page.route(pattern, (route) => (connected
      ? route.fulfill({ status: 200, json: { models: [] } })
      : route.abort('connectionrefused')));
  }

  // Mock both direct localhost:3000 AND the Vite /whisper proxy path
  const healthPatterns = ['**/localhost:3000/health', '**/whisper/health'];
  for (const pattern of healthPatterns) {
    await page.route(pattern, async (route) => {
      if (!connected) {
        return route.abort('connectionrefused');
      }
      return route.fulfill({
        status: 200,
        json: {
          status: 'ok',
          device: 'cuda',
          gpu: 'NVIDIA GeForce RTX 5050 Laptop GPU',
          current_model: model,
          downloaded_models: [model],
          // השרת האמיתי מדווח על כך, וסימון "שרת מחובר" נשען על זה.
          // בלי השדה הזה ההדמיה נראתה מנותקת אף שהוגדרה כמחוברת.
          ffmpeg_available: true,
        },
      });
    });
  }

  const audioSessionPatterns = ['**/localhost:3000/audio-sessions**', '**/whisper/audio-sessions**'];
  for (const pattern of audioSessionPatterns) {
    await page.route(pattern, async (route) => {
      if (!connected) return route.abort('connectionrefused');
      if (route.request().method() === 'DELETE') {
        return route.fulfill({ status: 200, json: { deleted: true } });
      }
      if (route.request().method() === 'GET') {
        return route.fulfill({ status: 200, json: { audio_session_id: 'audio-session-e2e', duration: 5, file_size: 244 } });
      }
      return route.fulfill({
        status: 200,
        json: { audio_session_id: 'audio-session-e2e', duration: 5, file_size: 244, reused: false, expires_in: 7200 },
      });
    });
  }

  const transcribePatterns = ['**/localhost:3000/transcribe-stream', '**/whisper/transcribe-stream'];
  for (const pattern of transcribePatterns) {
    await page.route(pattern, async (route) => {
      if (!connected) return route.abort('connectionrefused');
      onTranscribeRequest?.(route.request().postData() ?? '');
      // Return a simple SSE mock with a done event
      const words = JSON.stringify(wordTimings);
      const repairPart = (repair ? `,"repair":${JSON.stringify(repair)}` : '')
        + (runReport ? `,"run_report":${JSON.stringify(runReport)}` : '');

      /*
        השהיה לפני התשובה.

        הדמיה כאן מגישה גוף אחד ואינה יכולה לזרום באמת, ולכן אי אפשר
        לראות דרכה אחוזים עולים. מה שכן אפשר לבדוק הוא שמד ההתקדמות
        מופיע בזמן ההמתנה, במקום מסך שנראה תקוע. תרגום הודעות השרת
        לעברית נבדק בנפרד, בבדיקת יחידה.
      */
      if (stagedProgress) {
        await new Promise((resolve) => setTimeout(resolve, stageDelayMs));
      }

      const sseBody = [
        `data: {"type":"source","duration":${durationSec},"audio_session_id":"audio-session-e2e","session_reused":true}\n\n`,
        `data: {"type":"preprocessing","duration":${durationSec},"message":"Preparing audio and VAD"}\n\n`,
        `data: {"type":"info","duration":${durationSec}}\n\n`,
        `data: {"type":"segment","text":${JSON.stringify(text)},"progress":100,"words":${words}}\n\n`,
        `data: {"type":"done","text":${JSON.stringify(text)},"duration":${durationSec},"language":"he","model":"${model}","processing_time":1.2,"wordTimings":${words}${repairPart}}\n\n`,
      ].join('');
      return route.fulfill({
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
        body: sseBody,
      });
    });
  }

  /*
    טעינת המנוע מראש והעלאת הקובץ לשרת.

    שתי הבקשות האלה לא היו מדומות, ולכן בדיקות הדפדפן פנו לשרת התמלול האמיתי:
    הוא טען מנוע של כמה ג'יגה לכרטיס המסך בזמן הבדיקות, והתוצאה של הבדיקה הייתה
    תלויה במה שרץ במחשב. עכשיו שתיהן נענות כאן, מיד.
  */
  const preloadPatterns = ['**/localhost:3000/preload-stream', '**/whisper/preload-stream'];
  for (const pattern of preloadPatterns) {
    await page.route(pattern, async (route) => {
      if (!connected) return route.abort('connectionrefused');
      return route.fulfill({
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
        body: 'data: {"type":"status","status":"ready","elapsed":0.1,"message":"Model ready"}\n\n',
      });
    });
  }

  const stagePatterns = ['**/localhost:3000/stage-audio', '**/whisper/stage-audio'];
  for (const pattern of stagePatterns) {
    await page.route(pattern, async (route) => {
      if (!connected) return route.abort('connectionrefused');
      return route.fulfill({ status: 200, json: { stage_id: 'stage-e2e' } });
    });
  }

  const shutdownPatterns = ['**/localhost:3000/shutdown', '**/whisper/shutdown'];
  for (const pattern of shutdownPatterns) {
    await page.route(pattern, async (route) => {
      return route.fulfill({ status: 200, json: { status: 'shutting_down' } });
    });
  }

  const modelsPatterns = ['**/localhost:3000/models', '**/whisper/models'];
  for (const pattern of modelsPatterns) {
    await page.route(pattern, async (route) => {
      return route.fulfill({
        status: 200,
        json: { models: [model], current: model },
      });
    });
  }

  const downloadedModelsPatterns = ['**/localhost:3000/downloaded-models', '**/whisper/downloaded-models'];
  for (const pattern of downloadedModelsPatterns) {
    await page.route(pattern, async (route) => {
      return route.fulfill({
        status: 200,
        json: { models: [{ name: model, size_mb: 1500 }] },
      });
    });
  }

  // Also block convert-mp3 to prevent tests from hitting real server
  const convertPatterns = ['**/localhost:3000/convert-mp3', '**/whisper/convert-mp3'];
  for (const pattern of convertPatterns) {
    await page.route(pattern, async (route) => {
      if (!connected) return route.abort('connectionrefused');
      return route.abort('connectionrefused');
    });
  }
}

/** Create a minimal WAV file buffer for upload tests */
export function createTestAudioBuffer(): Buffer {
  // Minimal valid WAV: 44-byte header + 100 samples of silence
  const numSamples = 100;
  const dataSize = numSamples * 2; // 16-bit
  const fileSize = 44 + dataSize;
  const buf = Buffer.alloc(fileSize);

  // RIFF header
  buf.write('RIFF', 0);
  buf.writeUInt32LE(fileSize - 8, 4);
  buf.write('WAVE', 8);

  // fmt chunk
  buf.write('fmt ', 12);
  buf.writeUInt32LE(16, 16);     // chunk size
  buf.writeUInt16LE(1, 20);      // PCM
  buf.writeUInt16LE(1, 22);      // mono
  buf.writeUInt32LE(16000, 24);  // sample rate
  buf.writeUInt32LE(32000, 28);  // byte rate
  buf.writeUInt16LE(2, 32);      // block align
  buf.writeUInt16LE(16, 34);     // bits per sample

  // data chunk
  buf.write('data', 36);
  buf.writeUInt32LE(dataSize, 40);
  // silence (zeros) — already initialized by Buffer.alloc

  return buf;
}

/**
 * ממתין שהאפליקציה תסיים לעלות.
 *
 * בדף יש שלד פתיחה (`boot-skeleton`) שנמחק ברגע שהאפליקציה עולה.
 * במצב פיתוח הטעינה אורכת כעשר שניות — יותר ממאתיים קבצים נטענים
 * אחד-אחד — ובדיקה שבודקת מיד אחרי הניווט מוותרת אחרי חמש שניות
 * ונכשלת על דף שעוד לא קיים. זה מה שהפיל בדיקות התחברות ותמלול
 * באופן הפכפך: כשקבצים כבר היו בזיכרון הן עברו, וכשלא — נכשלו.
 *
 * כתובת שאינה האפליקציה אינה מכילה שלד כזה, ולכן ההמתנה מסתיימת
 * מיד ואינה מפריעה.
 */
export async function waitForAppBoot(page: Page, timeoutMs = 30_000): Promise<void> {
  try {
    await page.waitForFunction(
      () => !document.getElementById('boot-skeleton'),
      undefined,
      { timeout: timeoutMs },
    );
  } catch {
    // האפליקציה לא עלתה בזמן. לא נכשלים כאן — הבדיקה עצמה תדווח
    // על מה שחסר, וזה הסבר ברור יותר מאשר כישלון בהמתנה.
  }
}

/**
 * מגן על שרת התמלול האמיתי מפני בדיקות הדפדפן.
 *
 * שרת הפיתוח מעביר כל בקשה ל-/whisper אל השרת האמיתי שרץ במחשב. בדיקה שלוחצת
 * על "כבה שרת" או "טען מודל", ושכחה לדמות את הבקשה, פעלה לכן על השרת האמיתי:
 * ב-29.11.2026 הוא נסגר כך ארבע פעמים בשעה אחת, בכל הרצה של הבדיקות, וטען מנוע
 * של כמה ג'יגה לכרטיס המסך. מי שתמלל באותו רגע היה מאבד את העבודה.
 *
 * כאן הבקשות ההרסניות נענות בתשובה מדומה, לכל הבדיקות. בדיקה שמדמה אותן בעצמה
 * ממשיכה לעבוד כרגיל: הדמיה שנרשמת מאוחר יותר קודמת לזו.
 * הבדיקות החיות (PLAYWRIGHT_SUITE=live) צריכות את השרת האמיתי, ולכן אינן מוגנות.
 */
export async function shieldRealServer(page: Page): Promise<void> {
  if (process.env.PLAYWRIGHT_SUITE === 'live') return;
  await page.route(/\/(whisper\/shutdown|__api\/stop-server)(\?.*)?$/, (route) =>
    route.fulfill({ status: 200, json: { status: 'blocked-in-tests', ok: true } }));
  await page.route(/\/whisper\/(preload-stream)(\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      headers: { 'Content-Type': 'text/event-stream' },
      body: 'data: {"type":"status","status":"ready","elapsed":0.1,"message":"Model ready"}\n\n',
    }));
  await page.route(/\/whisper\/(load-model|unload-models)(\?.*)?$/, (route) =>
    route.fulfill({ status: 200, json: { status: 'blocked-in-tests', ok: true } }));
}

/**
 * Extended test fixture that provides common helpers.
 */
export const test = base.extend<{
  authenticatedPage: Page;
}>({
  /**
   * כל ניווט בבדיקה ממתין מעצמו שהאפליקציה תעלה. זה נעשה כאן, במקום
   * אחד, ולא בכל אחת ממאתיים הקריאות לניווט שפזורות בבדיקות.
   */
  page: async ({ page }, provide) => {
    await shieldRealServer(page);
    const navigate = page.goto.bind(page);
    (page as unknown as { goto: typeof page.goto }).goto = async (url, options) => {
      const response = await navigate(url, options);
      await waitForAppBoot(page);
      return response;
    };
    await provide(page);
  },

  authenticatedPage: async ({ page }, provide) => {
    await mockSupabase(page);
    await injectAuthSession(page);
    await mockLocalServer(page);
    await provide(page);
  },
});

export { expect } from '@playwright/test';

/** מעיר את המנוע שכבר במחשב: השרת משחרר אותו אחרי עשר דקות, והבדיקות מדולגות כשהוא אינו טעון. */
export async function warmLocalEngine(request: APIRequestContext): Promise<void> {
  await request.post('http://localhost:3000/load-model', {
    data: { model: 'ivrit-ai/whisper-large-v3-turbo-ct2', compute_type: 'int8_float16' },
    timeout: 240_000,
  }).catch(() => undefined);
}

/**
 * בחבילה החיה, שרת כבוי הוא כשל ולא דילוג.
 * בלי זה הבדיקות "עברו" בלי שנבדק בהן דבר (מפת הכשלים 06.12.2026, ממצא 20).
 * בשאר החבילות ממשיכים לדלג כרגיל.
 */
export function requireLiveServer(up: boolean, reason: string): void {
  if (process.env.PLAYWRIGHT_SUITE === 'live' && !up) {
    throw new Error(`${reason}. בחבילה החיה זה כשל ולא דילוג: הפעל את השרת והרץ שוב.`);
  }
  base.skip(!up, reason);
}
