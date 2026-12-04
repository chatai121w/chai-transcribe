/**
 * פנייה לנתיבי העוזר החי בשרת התמלול המקומי (server/live_assistant.py).
 * משותף לחלון העוזר ולמצב הסימון.
 */
import { fetchLocalServer, getServerUrl } from '@/lib/serverConfig';

export async function assistantCall(path: string, init?: RequestInit) {
  const response = await fetchLocalServer(`${getServerUrl()}${path}`, {
    ...init, headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
  });
  if (!response.ok) throw new Error((await response.json().catch(() => ({})))?.error || 'השרת לא ענה');
  return response.json();
}
