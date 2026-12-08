import { useEffect, useState } from "react";
import { fetchLocalServer, getServerUrl, shouldAutoCheckLocalServer } from "@/lib/serverConfig";
import { testingCenterUrl } from "@/lib/testingCenter";

/** קישור למרכז הבדיקות — רק כשהשרת שבמחשב פועל וכתובתו מקומית. אחרת null. */
export function useTestingCenterLink(): string | null {
  const [link, setLink] = useState<string | null>(null);

  useEffect(() => {
    const serverUrl = getServerUrl();
    const target = testingCenterUrl(serverUrl, window.location.hostname, localStorage.getItem("whisper_discovered_server_url"));
    if (!target || !shouldAutoCheckLocalServer(serverUrl)) {
      setLink(null);
      return;
    }
    let alive = true;
    const check = async () => {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 4000);
      try {
        const res = await fetchLocalServer(`${serverUrl}/health`, { signal: ctrl.signal });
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
