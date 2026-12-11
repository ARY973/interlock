/**
 * Where the API lives.
 *
 * EXPO_PUBLIC_* values are compiled into the bundle at export time, so a
 * change here needs a rebuild with `--clear` — Metro's transform cache will
 * otherwise ship the previous value.
 */
export const API_BASE_URL =
  process.env.EXPO_PUBLIC_API_URL?.trim() || 'http://127.0.0.1:8777/api/';

/** How often the screens re-read the API. Fast enough to feel live. */
export const POLL_INTERVAL_MS = 1500;

export function apiUrl(path: string): string {
  return API_BASE_URL.replace(/\/+$/, '/') + path.replace(/^\//, '');
}

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(apiUrl(path));
  if (!response.ok) {
    throw new Error(`GET ${path} failed with ${response.status}`);
  }
  return (await response.json()) as T;
}

export async function apiSend<T>(
  method: 'POST' | 'PATCH' | 'PUT' | 'DELETE',
  path: string,
  body?: unknown
): Promise<T> {
  const response = await fetch(apiUrl(path), {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`${method} ${path} failed with ${response.status}`);
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}
