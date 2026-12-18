import { test } from "node:test";
import assert from "node:assert/strict";
import { securityHeaders, validateHeaders } from "../src/security-headers.mjs";

const good = () => securityHeaders({ nonce: "abc123" });

test("honest headers still pass, case-insensitive names", () => {
  assert.deepEqual(validateHeaders(good()), { ok: true, problems: [] });
  const lower = Object.fromEntries(
    Object.entries(good()).map(([k, v]) => [k.toLowerCase(), v]));
  assert.equal(validateHeaders(lower).ok, true);
});

test("present but wrong values fail, not just missing ones", () => {
  const cases = [
    ["X-Content-Type-Options", "sniff"],
    ["Referrer-Policy", "unsafe-url"],
    ["Cross-Origin-Opener-Policy", "unsafe-none"],
    ["Cross-Origin-Resource-Policy", "cross-origin"],
    ["Permissions-Policy", "camera=*, microphone=(), geolocation=(), payment=()"],
    ["Permissions-Policy", "camera=(self), microphone=(), geolocation=(), payment=()"],
    ["Strict-Transport-Security", "max-age=0"],
    ["Strict-Transport-Security", "max-age=86400; includeSubDomains"],
    ["Strict-Transport-Security", "includeSubDomains"],
  ];
  for (const [name, value] of cases) {
    const r = validateHeaders({ ...good(), [name]: value });
    assert.equal(r.ok, false, `${name}: ${value}`);
    assert.match(r.problems.join(" "), new RegExp(name), name);
  }
});

test("weak CSP fails even with frame-ancestors present", () => {
  const csps = [
    "script-src 'unsafe-eval' https://evil.example; frame-ancestors 'none'",
    "default-src 'self'; script-src 'self' data:; frame-ancestors 'none'",
    "default-src 'self'; script-src 'self' blob:; frame-ancestors 'none'",
    // Duplicate directive: browsers honour the first, so a good second
    // copy must not hide a weak first one.
    "default-src 'self'; script-src 'unsafe-eval'; script-src 'self'; frame-ancestors 'none'",
    "default-src 'self'; frame-ancestors 'none'", // no script-src at all
    "default-src 'self'; script-src 'self'; object-src 'self'; frame-ancestors 'none'",
    "default-src 'self'; script-src 'self'; frame-ancestors 'self'",
    "default-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri *",
  ];
  for (const csp of csps) {
    const r = validateHeaders({ ...good(), "Content-Security-Policy": csp });
    assert.equal(r.ok, false, csp);
  }
});

test("bad input shape reports problems, never crashes or passes", () => {
  for (const bad of [null, undefined, [], "headers", 42]) {
    const r = validateHeaders(bad);
    assert.equal(r.ok, false, String(bad));
    assert.ok(r.problems.length > 0);
  }
  const r = validateHeaders({ ...good(), "Referrer-Policy": 42 });
  assert.equal(r.ok, false);
});

test("nonce cannot break out of the CSP or the header", () => {
  for (const nonce of ["", "a b", "x'; script-src *; a='", "a\r\nX-Evil: 1", "a;b", null, 42]) {
    assert.throws(() => securityHeaders({ nonce }), /nonce/, String(nonce));
  }
  assert.match(
    securityHeaders({ nonce: "AbC123+/=_-" })["Content-Security-Policy"],
    /'nonce-AbC123\+\/=_-'/);
});
