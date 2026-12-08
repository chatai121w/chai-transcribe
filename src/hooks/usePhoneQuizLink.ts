import { useEffect, useState } from "react";
import { getServerUrl } from "@/lib/serverConfig";
import { phoneQuizUrl } from "@/lib/testingCenter";

/** קישור "בדיקה בטלפון" — רק כשהאתר נפתח מהרשת הפרטית והשרת שבמחשב עונה. אחרת null. */
export function usePhoneQuizLink(): string | null {
  const [link, setLink] = useState<string | null>(null);

  useEffect(() => {
    const serverUrl = getServerUrl();
    const target = phoneQuizUrl(serverUrl, window.location.hostname);
    if (!target) {
      setLink(null);
      return;
    }
    let alive = true;
    const check = async () => {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 4000);
      try {
        const res = await fetch(`${serverUrl}/health`, { signal: ctrl.signal });
        const data = await res.json();
        if (alive) setLink(data?.status === "ok" ? target : null);
      } catch {
        if (alive) setLink(null);
      } finally {
        clearTimeout(timer);
      }
    };
    void check();
    const id = setInterval(check, 60_000);
    return () => { alive = false; clearInterval(id); };
  }, []);

  return link;
}
