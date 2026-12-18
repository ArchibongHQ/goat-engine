// Q56: security headers plus the no-secrets CI check.
export function securityHeaders({ cspReportOnly = false } = {}) {
  const csp = [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data: https:",
    "connect-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
  ].join("; ");
  return {
    [cspReportOnly ? "Content-Security-Policy-Report-Only" : "Content-Security-Policy"]: csp,
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains; preload",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
  };
}
export function validateHeaders(headers) {
  const required = ["Strict-Transport-Security", "X-Content-Type-Options", "Referrer-Policy", "Permissions-Policy"];
  const missing = required.filter((h) => !headers[h]);
  const hasCsp = Boolean(headers["Content-Security-Policy"] || headers["Content-Security-Policy-Report-Only"]);
  if (!hasCsp) missing.push("Content-Security-Policy");
  const csp = headers["Content-Security-Policy"] ?? "";
  const unsafe = [];
  if (csp.includes("'unsafe-eval'")) unsafe.push("unsafe-eval");
  if (csp.includes("'unsafe-inline'")) unsafe.push("unsafe-inline");
  if (/script-src[^;]*\*/.test(csp)) unsafe.push("script-src wildcard");
  return { ok: missing.length === 0 && unsafe.length === 0, missing, unsafe };
}

// Secret patterns for CI. Fixtures in tests build fake values at runtime so
// this file and the tests stay clean under their own scan.
export const SECRET_PATTERNS = Object.freeze([
  { name: "private-key-block", re: /-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----/ },
  { name: "aws-access-key", re: /\bAKIA[0-9A-Z]{16}\b/ },
  { name: "github-token", re: /\bgh[pousr]_[A-Za-z0-9_]{30,}\b/ },
  { name: "generic-api-key", re: /\bsk-[A-Za-z0-9_-]{20,}\b/ },
  { name: "bearer-token", re: /Bearer\s+[A-Za-z0-9._-]{30,}/ },
  { name: "assigned-secret", re: /\b(api[_-]?key|secret|password|token)\s*[:=]\s*["'][^"'\s]{12,}["']/i },
]);
export function scanForSecrets(text, path = "<text>") {
  const findings = [];
  const lines = String(text).split("\n");
  lines.forEach((line, i) => {
    for (const p of SECRET_PATTERNS) if (p.re.test(line)) findings.push({ path, line: i + 1, pattern: p.name });
  });
  return findings;
}
