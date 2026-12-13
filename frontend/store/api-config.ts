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

/**
 * The operator key.
 *
 * Reads are open to anyone with the link — a governance console nobody can
 * watch is not much of one. Writing needs this key, which an operator enters
 * once and the browser keeps. It never goes in the bundle: a secret compiled
 * into public JavaScript is not a secret.
 */
const KEY_STORAGE = 'interlock.operatorKey';

export function getOperatorKey(): string {
  try {
    return globalThis.localStorage?.getItem(KEY_STORAGE) ?? '';
  } catch {
    // Private windows and blocked site data both throw here.
    return '';
  }
}

export function setOperatorKey(key: string): void {
  try {
    if (key) globalThis.localStorage?.setItem(KEY_STORAGE, key);
    else globalThis.localStorage?.removeItem(KEY_STORAGE);
  } catch {
    // Nothing to do; the session simply stays read-only.
  }
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = 'ApiError';
  }
}

export function apiUrl(path: string): string {
  return API_BASE_URL.replace(/\/+$/, '/') + path.replace(/^\//, '');
}

export async function apiGet<T>(path: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path));
  } catch {
    // fetch rejects for a dead host, a blocked mixed-content request and a
    // CORS refusal alike, and the browser deliberately tells us which. Say
    // what can be checked rather than guessing.
    throw new ApiError(
      `Could not reach ${API_BASE_URL}. The API may be down, or this page may ` +
        `be blocked from calling it (mixed content or CORS).`,
      0
    );
  }
  if (!response.ok) {
    throw new ApiError(`GET ${path} failed with ${response.status}`, response.status);
  }
  return (await response.json()) as T;
}

export async function apiSend<T>(
  method: 'POST' | 'PATCH' | 'PUT' | 'DELETE',
  path: string,
  body?: unknown
): Promise<T> {
  const key = getOperatorKey();
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (key) headers['X-Interlock-Key'] = key;

  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(`Could not reach ${API_BASE_URL}.`, 0);
  }

  if (response.status === 403) {
    throw new ApiError(
      key
        ? 'That operator key was not accepted.'
        : 'This console is read-only. Enter the operator key to make changes.',
      403
    );
  }
  if (!response.ok) {
    // The server explains itself; pass that through rather than a status code.
    // DRF puts a written sentence in `detail`, so show that sentence rather
    // than the JSON it arrived in — a 409 on a hold someone else already
    // decided is something an operator reads, not debug output.
    let detail = '';
    try {
      const payload: unknown = await response.json();
      const written =
        payload && typeof payload === 'object'
          ? (payload as { detail?: unknown }).detail
          : undefined;
      detail =
        typeof written === 'string' && written
          ? written
          : typeof payload === 'object'
            ? JSON.stringify(payload)
            : String(payload);
    } catch {
      detail = await response.text().catch(() => '');
    }
    throw new ApiError(detail || `${method} ${path} failed (${response.status})`, response.status);
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}
