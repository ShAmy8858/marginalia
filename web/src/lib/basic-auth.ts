export type BasicAuthResult = "allowed" | "denied" | "disabled";

/** Shorter passwords switch the owner view off rather than protect it weakly. */
export const MIN_PASSWORD_LENGTH = 12;

/** Compare without stopping at the first difference, so timing does not reveal a prefix. */
export function constantTimeEqual(a: string, b: string): boolean {
  const left = new TextEncoder().encode(a);
  const right = new TextEncoder().encode(b);
  let difference = left.length ^ right.length;
  const length = Math.max(left.length, right.length);
  for (let index = 0; index < length; index += 1) {
    difference |= (left[index] ?? 0) ^ (right[index] ?? 0);
  }
  return difference === 0;
}

function decodeBase64Utf8(value: string): string | null {
  try {
    const bytes = Uint8Array.from(atob(value), (char) => char.charCodeAt(0));
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return null;
  }
}

/**
 * Check an Authorization header against the owner's credentials. The owner view is
 * "disabled" when credentials are not configured, so a missing env var never opens it.
 */
export function checkBasicAuth(
  header: string | null,
  user: string | undefined,
  password: string | undefined,
): BasicAuthResult {
  if (!user || !password || password.length < MIN_PASSWORD_LENGTH) return "disabled";
  const match = header?.match(/^Basic\s+([A-Za-z0-9+/=]+)$/i);
  const decoded = match?.[1] ? decodeBase64Utf8(match[1]) : null;
  if (!decoded) return "denied";
  const separator = decoded.indexOf(":");
  if (separator === -1) return "denied";
  const userOk = constantTimeEqual(decoded.slice(0, separator), user);
  const passwordOk = constantTimeEqual(decoded.slice(separator + 1), password);
  return userOk && passwordOk ? "allowed" : "denied";
}
