/**
 * סינון של מילים חשודות בבדיקת האיות לפי רשימת המילים שהמשתמש אישר.
 *
 * "אשר כנכון (לא לסמן בעתיד)" מבטיח שהמילה לא תסומן יותר. בדיקת האיות של העורך העשיר
 * לא הכירה את הרשימה הזאת, ולכן מילה שאושרה בתצוגה המסונכרנת המשיכה להיות מסומנת שם
 * (נמצא במיפוי העורך, 01.12.2026). הסינון כאן הוא הכלל המשותף: מה שאושר אינו חשוד.
 */
export function withoutApprovedWords<T extends { word: string }>(
  suspects: readonly T[],
  isApproved: (word: string) => boolean,
): T[] {
  return suspects.filter((suspect) => !isApproved(suspect.word));
}
