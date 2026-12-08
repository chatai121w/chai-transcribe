/**
 * Gemini API pricing (paid tier), USD per 1,000,000 tokens.
 * Source: https://ai.google.dev/gemini-api/docs/pricing (fetched 2026-07-22; Gemini 3.8 / 4 / Omni added 2026-12-08).
 *
 * NOTE: Google's free tier is $0. These numbers apply once the project is on
 * the paid tier. They're used to estimate cost from the token counters we
 * already record in `personalGemini.ts`.
 */

export interface GeminiModelPrice {
  /** USD per 1M input tokens (paid tier). */
  input: number;
  /** USD per 1M audio-input tokens when different from text input. */
  audioInput?: number;
  /** USD per 1M output tokens (paid tier, incl. thinking tokens). */
  output: number;
  /** Human-readable source label. */
  label: string;
}

/**
 * Keys are normalized model ids (no `google/` prefix, no `models/` prefix).
 * The `-latest` aliases point at the current stable model in that family.
 */
export const GEMINI_PRICING: Record<string, GeminiModelPrice> = {
  // Latest aliases — track the current stable pricing.
  "gemini-flash-latest":    { input: 0.50, audioInput: 1.00, output: 3.00,  label: "Gemini Flash (latest alias)" },
  "gemini-pro-latest":      { input: 2.00, audioInput: 2.00, output: 12.00, label: "Gemini Pro (latest alias)" },

  // Gemini 4 (08.12.2026). Argon נסגר ב-15.12.2026 ומופנה ל-Carbon במחיר של Carbon.
  "gemini-4-carbon":        { input: 4.00, output: 20.00, label: "Gemini 4 Carbon" },
  "gemini-4-argon":         { input: 4.00, output: 20.00, label: "Gemini 4 Argon (→ Carbon)" },
  "gemini-4-neon":          { input: 3.00, output: 15.00, label: "Gemini 4 Neon" },
  "gemini-4-hydrogen":      { input: 1.50, output: 7.50,  label: "Gemini 4 Hydrogen" },
  "gemini-omni-1.2-flash":  { input: 1.50, output: 9.00,  label: "Gemini Omni 1.2 Flash" },

  // Gemini 3.x
  // 3.8: מחיר מבצע עד 31.12.2026 (0.75 / 3.75); כאן המחיר הרגיל מ-2027, כדי שהתקרה לא תעבור בטעות
  "gemini-3.8-flash":       { input: 1.50, output: 7.50,  label: "Gemini 3.8 Flash" },
  "gemini-3.6-flash":       { input: 1.50, output: 7.50,  label: "Gemini 3.6 Flash" },
  "gemini-3.5-flash":       { input: 1.50, output: 9.00,  label: "Gemini 3.5 Flash" },
  "gemini-3.5-flash-lite":  { input: 0.30, output: 2.50,  label: "Gemini 3.5 Flash-Lite" },
  "gemini-3.1-pro-preview": { input: 2.00, audioInput: 2.00, output: 12.00, label: "Gemini 3.1 Pro Preview" },
  "gemini-3.1-flash-lite":  { input: 0.15, output: 1.20,  label: "Gemini 3.1 Flash-Lite" },
  "gemini-3-flash-preview": { input: 0.50, audioInput: 1.00, output: 3.00,  label: "Gemini 3 Flash Preview" },

  // Gemini 2.5.x (still callable for legacy users)
  "gemini-2.5-pro":         { input: 1.25, audioInput: 1.25, output: 10.00, label: "Gemini 2.5 Pro" },
  "gemini-2.5-flash":       { input: 0.30, audioInput: 1.00, output: 2.50,  label: "Gemini 2.5 Flash" },
  "gemini-2.5-flash-lite":  { input: 0.10, audioInput: 0.30, output: 0.40,  label: "Gemini 2.5 Flash-Lite" },

  // Gemini 2.0
  "gemini-2.0-flash":       { input: 0.10, audioInput: 0.70, output: 0.40,  label: "Gemini 2.0 Flash" },
  "gemini-2.0-flash-lite":  { input: 0.075, output: 0.30, label: "Gemini 2.0 Flash-Lite" },
};

// מנוע שאינו במחירון: הערכה זהירה (כמו גמיני 4 "ניאון"), כדי שהתקרה החודשית לא תעבור בגלל מחיר חסר
const FALLBACK_PRICE: GeminiModelPrice = {
  input: 3.00, output: 15.00, label: "Gemini (הערכה זהירה)",
};

/** Look up a price row by (possibly prefixed) model id. */
export function getGeminiPrice(model: string): GeminiModelPrice {
  const key = (model || "").replace(/^google\//, "").replace(/^models\//, "").trim();
  if (GEMINI_PRICING[key]) return GEMINI_PRICING[key];
  // Loose match: strip -preview / -exp / date suffixes.
  const loose = key.replace(/-(preview|exp|latest)$/i, "").replace(/-\d{4}$/, "");
  if (loose && GEMINI_PRICING[loose]) return GEMINI_PRICING[loose];
  return FALLBACK_PRICE;
}

/** Compute cost in USD for a given (model, prompt tokens, completion tokens). */
export function estimateGeminiCostUsd(
  model: string,
  promptTokens: number,
  completionTokens: number,
  inputModality: "text" | "audio" = "text",
): number {
  const p = getGeminiPrice(model);
  const inputRate = inputModality === "audio" ? (p.audioInput ?? p.input) : p.input;
  return (promptTokens / 1_000_000) * inputRate + (completionTokens / 1_000_000) * p.output;
}

/** Formats a USD cost with sensible precision (no fake precision on tiny values). */
export function formatUsd(cost: number): string {
  if (!Number.isFinite(cost) || cost <= 0) return "$0.00";
  if (cost < 0.01) return `$${cost.toFixed(4)}`;
  if (cost < 1) return `$${cost.toFixed(3)}`;
  return `$${cost.toFixed(2)}`;
}
