/**
 * המנועים שאומנו במחשב הזה ואושרו — כדי להציג אותם ברשימות בחירת המנוע.
 *
 * הרשימה מגיעה מהשרת המקומי, כי רק הוא יודע אילו מנועים אומנו ואילו מהם
 * עברו את שער האיכות. פונים אליו רק כשידוע שהוא מחובר: מדף ציבורי, פנייה
 * למחשב המקומי לפני שהמשתמש ביקש זאת נחסמת בדפדפן ומציפה את היומן בשגיאות.
 */
import { useEffect, useState } from "react";
import { fetchLocalServer, getServerUrl } from "@/lib/serverConfig";
import { rememberTrainedModels, trainedModels, type TranscriptionModel } from "@/lib/transcriptionModels";

type Fetcher = (url: string) => Promise<Response>;

/** מחזיר null כשהשרת לא ענה — כדי שכישלון רגעי לא יישמר כ"אין מנועים". */
export async function loadTrainedModels(
  fetcher: Fetcher = fetchLocalServer,
  base: string = getServerUrl(),
): Promise<TranscriptionModel[] | null> {
  try {
    const response = await fetcher(`${base}/training/models`);
    if (!response.ok) return null;
    const data = await response.json();
    return trainedModels(data?.models);
  } catch {
    return null;
  }
}

// נטען פעם אחת לכל טעינת דף, ומשותף לכל המסכים שמציגים רשימת מנועים
let cached: TranscriptionModel[] | null = null;
let pending: Promise<TranscriptionModel[] | null> | null = null;

/** השרת כבר ענה, ולכן ידוע אילו מנועים מאומנים יש במחשב הזה. */
export function trainedModelsKnown(): boolean {
  return cached !== null;
}

/** לבדיקות בלבד: מוחק את מה שנשמר. */
export function forgetTrainedModels(): void {
  cached = null;
  pending = null;
  rememberTrainedModels([]);
}

export function useTrainedModels(serverConnected: boolean): TranscriptionModel[] {
  const [models, setModels] = useState<TranscriptionModel[]>(cached ?? []);

  useEffect(() => {
    if (!serverConnected) return;
    if (cached) {
      setModels(cached);
      return;
    }
    let alive = true;
    pending ??= loadTrainedModels();
    void pending.then((list) => {
      pending = null;
      if (!list) return;                 // השרת לא ענה; ננסה שוב בחיבור הבא
      cached = list;
      rememberTrainedModels(list);
      if (alive) setModels(list);
    });
    return () => {
      alive = false;
    };
  }, [serverConnected]);

  return models;
}
