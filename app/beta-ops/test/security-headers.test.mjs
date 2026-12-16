import { test } from "node:test";
import assert from "node:assert/strict";
import { securityHeaders, validateHeaders } from "../src/security-headers.mjs";

test("default headers pass validation", () => {
  assert.deepEqual(validateHeaders(securityHeaders({ nonce: "abc123" })), { ok: true, problems: [] });
});

test("missing header fails", () => {
  const h = securityHeaders();
  delete h["Referrer-Policy"];
  const r = validateHeaders(h);
  assert.equal(r.ok, false);
  assert.match(r.problems.join(" "), /Referrer-Policy/);
});

test("unsafe-inline and wildcard CSP fail", () => {
  const h = { ...securityHeaders(), "Content-Security-Policy": "default-src * 'unsafe-inline'; frame-ancestors 'none'" };
  assert.equal(validateHeaders(h).ok, false);
});
