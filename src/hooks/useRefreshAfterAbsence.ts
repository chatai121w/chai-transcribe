import { useEffect, useRef } from 'react';

const LONG_ABSENCE_MS = 2 * 60_000;

/**
 * מרענן ברקע כשחוזרים ללשונית אחרי היעדרות ארוכה, שבה ייתכן שעדכונים חיים לא הגיעו
 * (מחשב שנרדם, רשת שנותקה). יציאה קצרה וחזרה אינה מרעננת דבר.
 */
export function useRefreshAfterAbsence(refresh: () => void, absenceMs = LONG_ABSENCE_MS): void {
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  useEffect(() => {
    let hiddenAt: number | null = document.visibilityState === 'hidden' ? Date.now() : null;
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') {
        hiddenAt = Date.now();
        return;
      }
      const away = hiddenAt === null ? 0 : Date.now() - hiddenAt;
      hiddenAt = null;
      if (away >= absenceMs) refreshRef.current();
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, [absenceMs]);
}
