import { beforeEach, describe, expect, it, vi } from "vitest";

// מנוע מדומה: כל מופע זוכר אם קרס. מופע שקרס ממשיך להיכשל, כמו במציאות (הזיכרון שלו פגום).
const engines: Array<{ crashed: boolean; terminated: boolean }> = [];
let crashNext = false;
let failLoads = 0;

vi.mock("@ffmpeg/core?url", () => ({ default: "core.js" }));
vi.mock("@ffmpeg/core/wasm?url", () => ({ default: "core.wasm" }));
vi.mock("@ffmpeg/util", () => ({
  toBlobURL: async (u: string) => u,
  fetchFile: async () => new Uint8Array([1]),
}));
vi.mock("./conversionRouter", () => ({
  chooseConversionPath: async () => "browser",
  isServerAvailable: async () => false,
  convertOnServer: async () => { throw new Error("no server"); },
}));
vi.mock("@ffmpeg/ffmpeg", () => ({
  FFmpeg: class {
    crashed = false;
    terminated = false;
    constructor() { engines.push(this); }
    async load() { if (failLoads > 0) { failLoads--; throw new Error("load failed"); } }
    on() {}
    off() {}
    terminate() { this.terminated = true; }
    async writeFile() {}
    async deleteFile() {}
    async readFile() { return new Uint8Array([1, 2]); }
    async exec() {
      if (crashNext) { crashNext = false; this.crashed = true; }
      if (this.crashed) throw new WebAssembly.RuntimeError("memory access out of bounds");
      return 0;
    }
  },
}));

const file = (name: string) => new File(["x"], name, { type: "audio/wav" });

async function load() {
  vi.resetModules();
  return import("./ffmpegConverter");
}

type Converter = Awaited<ReturnType<typeof load>>;
function run(mod: Converter, name: string, format: "mp3" | "opus" = "mp3") {
  return new Promise<{ status: string; error?: string }>((resolve) => {
    let id = "";
    const off = mod.onJobUpdate((job) => {
      if (job.id === id && (job.status === "done" || job.status === "error")) {
        off();
        // להמתין שההמרה תסיים גם את הניקוי שלה (החזרת המנוע למאגר)
        setTimeout(() => resolve({ status: job.status, error: job.error }), 20);
      }
    });
    id = mod.convertAudio(file(name), format).id;
  });
}

beforeEach(() => {
  engines.length = 0;
  crashNext = false;
  failLoads = 0;
  URL.createObjectURL = vi.fn(() => "blob:x");
});

describe("הגדרות הקידוד לאופוס בדפדפן", () => {
  it("בשני ערוצים רמת המאמץ נשארת בטווח שבו המקודד בדפדפן אינו קורס", async () => {
    const { getOutputFfmpegArgs } = await load();
    for (const quality of ["recommended", "high", "maximum"] as const) {
      const args = getOutputFfmpegArgs("opus", quality);
      const value = (flag: string) => args[args.indexOf(flag) + 1];
      if (value("-ac") === "2") {
        expect(value("-application")).toBe("audio");
        expect(Number(value("-compression_level"))).toBeLessThanOrEqual(4);
      }
    }
  });
});

describe("מנוע שקרס", () => {
  it("אינו חוזר לשימוש: ההמרה הבאה מקבלת מנוע חדש ומצליחה", async () => {
    const mod = await load();
    crashNext = true;
    expect((await run(mod, "a.wav", "opus")).status).toBe("error");
    expect((await run(mod, "b.wav")).status).toBe("done");
    expect(engines).toHaveLength(2);
    expect(engines[0].terminated).toBe(true);
  });

  it("ההודעה למשתמש בעברית, בלי הטקסט הטכני", async () => {
    const mod = await load();
    crashNext = true;
    const { error } = await run(mod, "a.wav", "opus");
    expect(error).toContain("מנוע ההמרה בדפדפן קרס");
    expect(error).not.toMatch(/memory|RuntimeError/i);
  });

  it("מנוע תקין כן משמש שוב", async () => {
    const mod = await load();
    await run(mod, "a.wav");
    await run(mod, "b.wav");
    expect(engines).toHaveLength(1);
  });
});

it("שלוש טעינות שנכשלו אינן תוקעות את ההמרה הרביעית", async () => {
  const mod = await load();
  failLoads = 3;
  for (const name of ["a.wav", "b.wav", "c.wav"]) expect((await run(mod, name)).status).toBe("error");
  expect((await run(mod, "d.wav")).status).toBe("done");
});
