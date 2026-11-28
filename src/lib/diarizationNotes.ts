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
