import { describe, expect, it } from "vitest";
import { BALANCED_BEAM_SIZE, upgradedBeamSize } from "./beamUpgrade";

describe("העברת רוחב החיפוש ל-5 (09.12.2026)", () => {
  it("מאוזן עם רוחב 1 או 'לפי ערכה' עובר ל-5", () => {
    expect(BALANCED_BEAM_SIZE).toBe(5);
    expect(upgradedBeamSize("balanced", 1)).toBe(5);
    expect(upgradedBeamSize("balanced", 0)).toBe(5);
    expect(upgradedBeamSize("balanced", null)).toBe(5);
    expect(upgradedBeamSize(undefined, 1)).toBe(5);
  });

  it("לא נוגע בבחירה אחרת", () => {
    expect(upgradedBeamSize("fast", 1)).toBeNull();      // מהיר נשאר מהיר
    expect(upgradedBeamSize("accurate", 5)).toBeNull();
    expect(upgradedBeamSize("balanced", 3)).toBeNull();  // מי שבחר 3 ביד
    expect(upgradedBeamSize("balanced", 5)).toBeNull();  // כבר 5
  });
});
