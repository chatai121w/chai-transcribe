/**
 * הטקסטים שמסבירים למשתמש באיזו שיטה זוהו הדוברים.
 *
 * למה זה קובץ נפרד: בתחתית הדף היה כתוב תמיד "לזיהוי מדויק יותר, הזן
 * מפתח" — גם כשהמפתח כבר הוזן והמודל האמיתי רץ. הודעה שאינה תלויה במה
 * שקרה בפועל היא הודעה מטעה. כאן ההודעה נקבעת לפי השיטה שהשרת דיווח
 * שהשתמש בה.
 */

/** השיטה הפשוטה: ניחוש לפי הפסקות שקט, בלי מודל דוברים. */
export function isSilenceGapMethod(method?: string | null): boolean {
  return (method ?? "").toLowerCase().includes("silence-gap");
}

/** מודל דוברים אמיתי השתתף בזיהוי. */
export function usedSpeakerModel(method?: string | null): boolean {
  const value = (method ?? "").toLowerCase();
  if (value === "diarizen") return true;
  return value.includes("pyannote") && !value.endsWith("silence-gap");
}

/** שם השיטה בעברית, להצגה ליד התוצאה. */
export function methodLabel(method?: string | null): string {
  const value = (method ?? "").toLowerCase();
  if (!value) return "";
  if (value === "diarizen") return "המנוע החדש";
  if (value === "pyannote") return "מודל דוברים";
  if (value === "whisperx+pyannote") return "יישור מילים + מודל דוברים";
  if (value === "whisperx+silence-gap") return "יישור מילים + הפסקות שקט";
  if (value === "silence-gap") return "הפסקות שקט בלבד";
  if (value === "loaded") return "נטען מהשמורים";
  if (value === "background") return "עובד ברקע";
  if (value.includes("gap-detection")) return "זיהוי לפי הפסקות";
  return method ?? "";
}

/** ההסבר שבתחתית הדף, במצב "מקומי". */
export function localModeNote(method?: string | null): string {
  if (!method) {
    return "זיהוי דוברים במחשב שלך: תמלול מלא, ואחריו מודל שמזהה מי דיבר מתי. כל מילה משויכת לדובר שלה.";
  }
  if (isSilenceGapMethod(method) && !usedSpeakerModel(method)) {
    return "שים לב: מודל הדוברים לא הופעל, והחלוקה נעשתה לפי הפסקות שקט בלבד — זו שיטה חלשה בהרבה. "
      + "כדי להפעיל את המודל צריך שהוא יהיה מותקן במחשב, או להזין מפתח גישה שיאפשר להוריד אותו.";
  }
  if ((method ?? "").toLowerCase() === "diarizen") {
    return "הדוברים זוהו במנוע החדש, וכל מילה שויכה לדובר שלה.";
  }
  if (usedSpeakerModel(method)) {
    return "הדוברים זוהו במודל דוברים, וכל מילה שויכה לדובר שלה.";
  }
  return "זיהוי דוברים במחשב שלך.";
}

/** מה שהשרת מדווח על השלמת דיבור שהתמלול דילג עליו. */
export interface RepairReport {
  regions?: number;
  repaired_regions?: number;
  words_before?: number;
  words_after?: number;
  failed_clips?: number;
  loops_fixed?: number;
  stuck_removed?: number;
}

/**
 * הערה למשתמש כשהשרת השלים דיבור שהתמלול הראשון דילג עליו.
 * null = לא הושלם דבר, ואין מה לומר.
 */
export function repairNote(repair?: RepairReport | null): string | null {
  if (!repair) return null;
  const parts: string[] = [];
  const fixed = repair.repaired_regions ?? 0;
  if (fixed > 0) {
    const added = Math.max(0, (repair.words_after ?? 0) - (repair.words_before ?? 0));
    const places = fixed === 1 ? "קטע אחד" : `${fixed} קטעים`;
    parts.push(added > 0
      ? `הושלמו ${places} שהתמלול דילג עליהם (${added} מילים נוספו)`
      : `הושלמו ${places} שהתמלול דילג עליהם`);
  }
  // רצף תקוע: המנוע חזר על אותה מילה שוב ושוב, או נתקע בתוך מילה אחת
  const stuck = (repair.loops_fixed ?? 0) + (repair.stuck_removed ?? 0);
  if (stuck > 0) {
    parts.push(stuck === 1 ? "תוקן מקום אחד שבו התמלול נתקע" : `תוקנו ${stuck} מקומות שבהם התמלול נתקע`);
  }
  return parts.length ? parts.join(" · ") : null;
}

/**
 * הודעת הסיום של תמלול רגיל, בעברית בלבד.
 *
 * אם השרת השלים דיבור שדילגו עליו, זה נאמר כאן — באותה הודעה. הודעה נפרדת
 * נדרסה מיד, כי האתר מציג הודעה אחת בכל רגע.
 */
export function transcriptionDoneMessage(processingSeconds?: number | null, repairMessage?: string | null): string {
  const seconds = typeof processingSeconds === "number" && Number.isFinite(processingSeconds)
    ? Math.round(processingSeconds)
    : null;
  const took = seconds === null ? "התמלול הושלם" : `התמלול הושלם ב-${seconds} שניות`;
  return repairMessage ? `${took}. ${repairMessage}. עובר לעריכת הטקסט.` : `${took}. עובר לעריכת הטקסט.`;
}
