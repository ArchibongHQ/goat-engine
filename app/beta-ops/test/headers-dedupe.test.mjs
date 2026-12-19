// Q56 dedupe: one source of truth for security headers.
// beta-ops security-headers.mjs is canonical. The qqueue band module
// and the liveproof copy must delegate to it, and the public app must
// send the canonical set on a real (fake, localhost) request.
import { test } from "node:test";
import assert from "node:assert/strict";
import { securityHeaders, validateHeaders } from "../src/security-headers.mjs";
import * as qqueue from "../../qqueue/ai-security/src/headers.mjs";
import * as liveproof from "../../liveproof-q45plus/src/liveproof.mjs";
import { createApp } from "../../public-app/server.mjs";

test("canonical set carries the strongest value from each old copy", () => {
  const h = securityHeaders({ nonce: "abc123" });
  assert.equal(h["X-Frame-Options"], "DENY");
  assert.equal(h["Cross-Origin-Resource-Policy"], "same-origin");
  assert.match(h["Permissions-Policy"], /payment=\(\)/);
  assert.match(h["Strict-Transport-Security"], /max-age=63072000/);
  assert.match(h["Strict-Transport-Security"], /includeSubDomains/);
  assert.ok(!h["Content-Security-Policy"].includes("img-src 'self' data: https:"));
  assert.deepEqual(validateHeaders(h), { ok: true, problems: [] });
});

test("validator refuses a weaker or missing X-Frame-Options", () => {
  const good = securityHeaders({ nonce: "abc123" });
  assert.equal(validateHeaders({ ...good, "X-Frame-Options": "SAMEORIGIN" }).ok, false);
  const missing = { ...good };
  delete missing["X-Frame-Options"];
  assert.equal(validateHeaders(missing).ok, false);
});

test("caller CSP and localhost HSTS opt-out stay fail-closed", () => {
  const h = securityHeaders({ csp: "default-src 'self'; frame-ancestors 'none'", hsts: false });
  assert.equal(h["Content-Security-Policy"], "default-src 'self'; frame-ancestors 'none'");
  assert.equal(h["Strict-Transport-Security"], undefined);
  assert.equal(h["X-Frame-Options"], "DENY");
  // A deploy set without HSTS must not pass the deploy validator.
  assert.equal(validateHeaders(h).ok, false);
  for (const csp of ["", "  ", "default-src 'self'\r\nX-Evil: 1", 42]) {
    assert.throws(() => securityHeaders({ csp }), /csp/, String(csp));
  }
});

test("qqueue and liveproof copies delegate, secret scan stays", () => {
  assert.equal(qqueue.securityHeaders, securityHeaders);
  assert.equal(qqueue.validateHeaders, validateHeaders);
  const fake = ["sk", "-", "A".repeat(24)].join("");
  assert.equal(qqueue.scanForSecrets(`value ${fake} here`).length, 1);
  assert.deepEqual(liveproof.securityHeaders("abc123"), securityHeaders({ nonce: "abc123" }));
  assert.equal(liveproof.checkHeadersCi(liveproof.securityHeaders()).ok, true);
  const weak = liveproof.checkHeadersCi({ "Content-Security-Policy": "default-src * 'unsafe-inline'" });
  assert.equal(weak.ok, false);
  assert.ok(weak.problems.length >= 3);
  assert.match(weak.gate, /CI/);
});

test("public app fake request sends the canonical set, HSTS off on localhost", async () => {
  const server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  try {
    const r = await fetch(`http://127.0.0.1:${server.address().port}/health`);
    await r.text();
    assert.equal(r.headers.get("x-frame-options"), "DENY");
    assert.equal(r.headers.get("x-content-type-options"), "nosniff");
    assert.equal(r.headers.get("referrer-policy"), "strict-origin-when-cross-origin");
    assert.equal(r.headers.get("cross-origin-opener-policy"), "same-origin");
    assert.equal(r.headers.get("cross-origin-resource-policy"), "same-origin");
    assert.match(r.headers.get("permissions-policy"), /payment=\(\)/);
    assert.match(r.headers.get("content-security-policy"), /frame-ancestors 'none'/);
    assert.equal(r.headers.get("strict-transport-security"), null);
  } finally {
    server.close();
  }
});
