// Security response headers (Q56 local skeleton).
// Every deploy must pass validateHeaders; a missing header is a failing test, not a comment.
export function securityHeaders({ nonce = "PLACEHOLDER_NONCE" } = {}) {
  return {
    "Content-Security-Policy": [
      "default-src 'self'",
      `script-src 'self' 'nonce-${nonce}'`,
      "style-src 'self'",
      "img-src 'self' data:",
      "connect-src 'self'",
      "frame-ancestors 'none'",
      "base-uri 'self'",
      "form-action 'self'",
    ].join("; "),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
  };
}

const REQUIRED = Object.keys(securityHeaders());

export function validateHeaders(headers) {
  const lower = Object.fromEntries(Object.entries(headers).map(([k, v]) => [k.toLowerCase(), v]));
  const missing = REQUIRED.filter((k) => !lower[k.toLowerCase()]);
  const problems = [...missing.map((k) => `missing ${k}`)];
  const csp = lower["content-security-policy"] ?? "";
  if (csp && !csp.includes("frame-ancestors 'none'")) problems.push("CSP must set frame-ancestors 'none'");
  if (csp && csp.includes("unsafe-inline")) problems.push("CSP must not allow unsafe-inline");
  if (csp && csp.includes("*")) problems.push("CSP must not use wildcard sources");
  return { ok: problems.length === 0, problems };
}
