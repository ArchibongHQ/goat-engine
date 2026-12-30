// Q56: security headers plus the no-secrets CI check.
// Headers have one source of truth, beta-ops security-headers.mjs.
// This module re-exports it so band imports keep working; the old
// copy here was weaker (report-only option, img-src https:, no
// Cross-Origin-Resource-Policy, presence-only validation), so
// delegating strengthens every caller. The secret scanner below is
// this band's own and stays.
export { securityHeaders, validateHeaders } from "../../../beta-ops/src/security-headers.mjs";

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
