// Security response headers (Q56 local skeleton).
// Every deploy must pass validateHeaders; a missing or weak header is a
// failing test, not a comment. Present is not enough: each value must
// meet the bar below, and bad input reports problems instead of
// crashing or passing.
export function securityHeaders({ nonce = "PLACEHOLDER_NONCE" } = {}) {
  // The nonce lands inside a quoted CSP token and a response header.
  // Anything outside the base64-ish alphabet could break out of the
  // token, add directives, or split the header, so refuse it.
  if (typeof nonce !== "string" || !/^[A-Za-z0-9+/=_-]+$/.test(nonce)) {
    throw new Error("nonce must be a non-empty base64-style token");
  }
  return {
    "Content-Security-Policy": [
      "default-src 'self'",
      `script-src 'self' 'nonce-${nonce}'`,
      "style-src 'self'",
      "img-src 'self' data:",
      "connect-src 'self'",
      "object-src 'none'",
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

// Exact values for the headers with one right answer. A weaker value
// that is merely present must fail.
const EXACT = {
  "x-content-type-options": ["X-Content-Type-Options", "nosniff"],
  "referrer-policy": ["Referrer-Policy", "strict-origin-when-cross-origin"],
  "cross-origin-opener-policy": ["Cross-Origin-Opener-Policy", "same-origin"],
  "cross-origin-resource-policy": ["Cross-Origin-Resource-Policy", "same-origin"],
};

// CSP sources allowed per directive. Anything else (hosts, schemes,
// unsafe tokens, wildcards) fails. Nonce and hash tokens are allowed
// where scripts and styles need them.
const CSP_ALLOWED = {
  "default-src": ["'self'"],
  "script-src": ["'self'"],
  "style-src": ["'self'"],
  "img-src": ["'self'", "data:"],
  "connect-src": ["'self'"],
  "object-src": ["'none'"],
  "frame-ancestors": ["'none'"],
  "base-uri": ["'self'"],
  "form-action": ["'self'"],
};
const NONCE_OR_HASH = /^'(nonce|sha256|sha384|sha512)-[A-Za-z0-9+/=_-]+'$/;

function cspProblems(csp) {
  const problems = [];
  const seen = new Map();
  for (const part of csp.split(";")) {
    const tokens = part.trim().split(/\s+/).filter(Boolean);
    if (!tokens.length) continue;
    const [name, ...sources] = tokens;
    const directive = name.toLowerCase();
    // Browsers honour the first copy of a directive, so a second copy
    // must never hide a weak first one.
    if (seen.has(directive)) {
      problems.push(`CSP repeats ${directive}; first copy wins in browsers`);
      continue;
    }
    seen.set(directive, sources);
    const allowed = CSP_ALLOWED[directive];
    if (!allowed) {
      problems.push(`CSP directive ${directive} is not in the allowed set`);
      continue;
    }
    for (const source of sources) {
      const ok = allowed.includes(source)
        || ((directive === "script-src" || directive === "style-src")
          && NONCE_OR_HASH.test(source));
      if (!ok) problems.push(`CSP ${directive} source ${source} is not allowed`);
    }
    if (!sources.length) problems.push(`CSP ${directive} has no sources`);
  }
  for (const directive of Object.keys(CSP_ALLOWED)) {
    if (!seen.has(directive)) problems.push(`CSP is missing ${directive}`);
  }
  return problems;
}

export function validateHeaders(headers) {
  if (!headers || typeof headers !== "object" || Array.isArray(headers)) {
    return { ok: false, problems: ["headers must be an object of name to value"] };
  }
  const lower = {};
  for (const [k, v] of Object.entries(headers)) lower[k.toLowerCase()] = v;
  const problems = [];
  for (const name of REQUIRED) {
    const value = lower[name.toLowerCase()];
    if (typeof value !== "string" || !value.trim()) {
      problems.push(`missing ${name}`);
    }
  }
  for (const [key, [name, want]] of Object.entries(EXACT)) {
    const value = lower[key];
    if (typeof value === "string" && value.trim()
      && value.trim().toLowerCase() !== want) {
      problems.push(`${name} must be ${want}, got ${value.trim()}`);
    }
  }
  const permissions = lower["permissions-policy"];
  if (typeof permissions === "string" && permissions.trim()) {
    for (const feature of ["camera", "microphone", "geolocation", "payment"]) {
      if (!new RegExp(`(^|,)\\s*${feature}=\\(\\s*\\)`).test(permissions)) {
        problems.push(`Permissions-Policy must deny ${feature} with ${feature}=()`);
      }
    }
  }
  const hsts = lower["strict-transport-security"];
  if (typeof hsts === "string" && hsts.trim()) {
    const m = hsts.match(/(?:^|;)\s*max-age\s*=\s*(\d+)\s*(?:;|$)/i);
    if (!m || Number(m[1]) < 31536000) {
      problems.push("Strict-Transport-Security max-age must be at least 31536000");
    }
    if (!/(?:^|;)\s*includesubdomains\s*(?:;|$)/i.test(hsts)) {
      problems.push("Strict-Transport-Security must set includeSubDomains");
    }
  }
  const csp = lower["content-security-policy"];
  if (typeof csp === "string" && csp.trim()) problems.push(...cspProblems(csp));
  return { ok: problems.length === 0, problems };
}
