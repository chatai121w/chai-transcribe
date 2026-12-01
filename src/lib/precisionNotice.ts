/**
 * הודעה למשתמש כשהתמלול רץ בדיוק נמוך ממה שהתבקש.
 *
 * כשאין מספיק זיכרון בכרטיס המסך (למשל כשתוכנת שרטוט פתוחה), השרת טוען את
 * המנוע בדיוק חישוב נמוך יותר או על המעבד. התמלול יוצא אז מעט שונה. עומס רגיל
 * משנה רק את המהירות; זה המקרה היחיד שבו הוא נוגע בתוצאה, ולכן אומרים אותו.
 */
export interface PrecisionDowngrade {
  reason?: string;
  requested?: string;
  actual?: string;
  device?: string;
}

export function precisionNotice(downgrade?: PrecisionDowngrade | null): string | null {
  if (!downgrade || !downgrade.reason) return null;
  if (downgrade.reason === "ran-on-processor") {
    return "לא היה מספיק מקום בכרטיס המסך, ולכן התמלול רץ על המעבד. הוא איטי יותר, והתוצאה עשויה להיות מעט שונה. כדי לקבל את התוצאה הרגילה: לסגור תוכנות שמשתמשות בכרטיס המסך ולתמלל שוב.";
  }
  if (downgrade.reason === "lower-precision") {
    return "לא היה מספיק מקום בכרטיס המסך, ולכן התמלול רץ בדיוק חישוב נמוך מהרגיל. התוצאה עשויה להיות מעט שונה. כדי לקבל את התוצאה הרגילה: לסגור תוכנות שמשתמשות בכרטיס המסך ולתמלל שוב.";
  }
  return null;
}
