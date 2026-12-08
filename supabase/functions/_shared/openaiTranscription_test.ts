import { assertEquals } from "jsr:@std/assert@1";
import {
  OPENAI_LEGACY_MODEL,
  OPENAI_SUCCESSOR_MODEL,
  postOpenAiTranscription,
  readOpenAiTranscriptionText,
} from "./openaiTranscription.ts";

const retiredBody = JSON.stringify({
  error: { message: "The model `whisper-1` does not exist or you do not have access to it.", code: "model_not_found" },
});

Deno.test("whisper-1 is used as today while it works", async () => {
  const models: string[] = [];
  const attempt = await postOpenAiTranscription(async (_url, init) => {
    models.push(String(init.body.get("model")));
    return new Response("שלום", { status: 200 });
  }, "k", new Blob(["a"]), "a.mp3", { language: "he", legacyResponseFormat: "text" }, true);
  assertEquals(models, [OPENAI_LEGACY_MODEL]);
  assertEquals(await readOpenAiTranscriptionText(attempt, { language: "he", legacyResponseFormat: "text" }), "שלום");
});

Deno.test("moves to gpt-transcribe in the Deno runtime once whisper-1 is gone", async () => {
  const models: string[] = [];
  const attempt = await postOpenAiTranscription(async (_url, init) => {
    const model = String(init.body.get("model"));
    models.push(model);
    return model === OPENAI_LEGACY_MODEL
      ? new Response(retiredBody, { status: 404 })
      : new Response(JSON.stringify({ text: "שלום" }), { status: 200 });
  }, "k", new Blob(["a"]), "a.mp3", { language: "he", legacyResponseFormat: "text" }, true);
  assertEquals(models, [OPENAI_LEGACY_MODEL, OPENAI_SUCCESSOR_MODEL]);
  assertEquals(await readOpenAiTranscriptionText(attempt, { language: "he", legacyResponseFormat: "text" }), "שלום");
});

Deno.test("a rate-limit failure is returned unchanged, with its headers", async () => {
  const attempt = await postOpenAiTranscription(
    async () => new Response("slow down", { status: 429, headers: { "retry-after": "3" } }),
    "k", new Blob(["a"]), "a.mp3", { language: "he", legacyResponseFormat: "text" }, true,
  );
  assertEquals(attempt.response.status, 429);
  assertEquals(attempt.response.headers.get("retry-after"), "3");
  assertEquals(await attempt.response.text(), "slow down");
});
