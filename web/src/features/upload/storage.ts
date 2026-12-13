/**
 * The upload's bearer token lives in sessionStorage: this tab only, gone when it closes.
 * There are no cookies. The server stores only a hash of the token.
 */

const KEY = "marginalia:upload";

export type StoredUpload = { token: string; expiresAt: string; filename: string };

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

export function loadUpload(now = Date.now()): StoredUpload | null {
  const raw = storage()?.getItem(KEY);
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as Partial<StoredUpload>;
    if (
      typeof value.token === "string" &&
      typeof value.expiresAt === "string" &&
      typeof value.filename === "string" &&
      Date.parse(value.expiresAt) > now
    ) {
      return { token: value.token, expiresAt: value.expiresAt, filename: value.filename };
    }
  } catch {
    // corrupt: forget it
  }
  clearUpload();
  return null;
}

export function saveUpload(value: StoredUpload): void {
  storage()?.setItem(KEY, JSON.stringify(value));
}

export function clearUpload(): void {
  storage()?.removeItem(KEY);
}
