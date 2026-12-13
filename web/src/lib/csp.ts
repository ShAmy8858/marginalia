type CspOptions = {
  nonce: string;
  apiUrl: string;
  /** next dev needs eval and a websocket for fast refresh. */
  dev: boolean;
  /** Upgrade http requests only when the site itself is served over https. */
  https: boolean;
};

function origin(url: string): string | null {
  try {
    return new URL(url).origin;
  } catch {
    return null;
  }
}

/**
 * The Content Security Policy for one response. Scripts need this response's nonce
 * ('strict-dynamic' lets Next.js's own chunks load). Styles allow inline because React
 * style attributes and next/font use them; no third-party origin is allowed anywhere except
 * the Marginalia API for fetch.
 */
export function buildCsp({ nonce, apiUrl, dev, https }: CspOptions): string {
  const api = origin(apiUrl);
  const directives: [string, string[]][] = [
    ["default-src", ["'self'"]],
    ["script-src", ["'self'", `'nonce-${nonce}'`, "'strict-dynamic'", ...(dev ? ["'unsafe-eval'"] : [])]],
    ["style-src", ["'self'", "'unsafe-inline'"]],
    ["img-src", ["'self'", "data:", "blob:"]],
    ["font-src", ["'self'"]],
    ["connect-src", ["'self'", ...(api ? [api] : []), ...(dev ? ["ws:"] : [])]],
    ["manifest-src", ["'self'"]],
    ["frame-ancestors", ["'none'"]],
    ["base-uri", ["'self'"]],
    ["form-action", ["'self'"]],
    ["object-src", ["'none'"]],
  ];
  const policy = directives.map(([name, values]) => `${name} ${values.join(" ")}`);
  if (https) policy.push("upgrade-insecure-requests");
  return policy.join("; ");
}
