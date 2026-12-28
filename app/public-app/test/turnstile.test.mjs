// Turnstile server check tests. Fake fetch only, no network, no real secret.
import test from "node:test";
import assert from "node:assert/strict";
import { verifyTurnstile } from "../turnstile.mjs";

const env = { TURNSTILE_SECRET_KEY: "test-secret-value" };
const okFetch = async () => ({ ok: true, status: 200, json: async () => ({ success: true, hostname: "example.test", action: "signup" }) });

test("missing token refuses with zero network", async () => {
  let calls = 0;
  const r = await verifyTurnstile({ env, token: "", form: "signup", fetchImpl: async () => { calls++; } });
  assert.equal(r.ok, false); assert.equal(r.reason, "turnstile_token_missing"); assert.equal(calls, 0);
});

test("unconfigured refuses outside explicit local mode, local is labelled never verified", async () => {
  const r = await verifyTurnstile({ env: {}, token: "tok", form: "signup", fetchImpl: okFetch });
  assert.equal(r.ok, false); assert.equal(r.reason, "turnstile_not_configured");
  const local = await verifyTurnstile({ env: { GOAT_ENV: "local" }, token: "tok", form: "signup", fetchImpl: okFetch });
  assert.equal(local.ok, true); assert.equal(local.verified, false); assert.equal(local.mode, "local");
});

test("success passes once, forged and replayed refuse by name", async () => {
  const good = await verifyTurnstile({ env, token: "tok", form: "signup", expectedHostname: "example.test", expectedAction: "signup", fetchImpl: okFetch });
  assert.equal(good.ok, true); assert.equal(good.verified, true);
  const forged = await verifyTurnstile({ env, token: "tok", form: "signup", fetchImpl: async () => ({ ok: true, status: 200, json: async () => ({ success: false, "error-codes": ["invalid-input-response"] }) }) });
  assert.equal(forged.ok, false); assert.equal(forged.reason, "turnstile_rejected"); assert.deepEqual(forged.errorCodes, ["invalid-input-response"]);
  const replay = await verifyTurnstile({ env, token: "tok", form: "signup", fetchImpl: async () => ({ ok: true, status: 200, json: async () => ({ success: false, "error-codes": ["timeout-or-duplicate"] }) }) });
  assert.equal(replay.ok, false); assert.equal(replay.reason, "turnstile_rejected");
});

test("hostname and action mismatch refuse", async () => {
  const h = await verifyTurnstile({ env, token: "tok", form: "signup", expectedHostname: "other.test", fetchImpl: okFetch });
  assert.equal(h.reason, "turnstile_hostname_mismatch");
  const a = await verifyTurnstile({ env, token: "tok", form: "signup", expectedAction: "login", fetchImpl: okFetch });
  assert.equal(a.reason, "turnstile_action_mismatch");
});

test("vendor error refuses by default, sign in only with explicit ruled policy, signup never", async () => {
  const boom = async () => { throw new Error("down"); };
  const d = await verifyTurnstile({ env, token: "tok", form: "sign_in", fetchImpl: boom });
  assert.equal(d.ok, false); assert.equal(d.reason, "turnstile_vendor_error");
  const allowed = await verifyTurnstile({ env, token: "tok", form: "sign_in", failurePolicy: "allow_sign_in_on_vendor_error", fetchImpl: boom });
  assert.equal(allowed.ok, true); assert.equal(allowed.verified, false); assert.equal(allowed.mode, "vendor_error_allowed");
  const signup = await verifyTurnstile({ env, token: "tok", form: "signup", failurePolicy: "allow_sign_in_on_vendor_error", fetchImpl: boom });
  assert.equal(signup.ok, false);
});

test("timeout and malformed reply refuse, secret never returns", async () => {
  const slow = async (url, opts) => new Promise((resolve, reject) => { opts.signal.addEventListener("abort", () => reject(new Error("aborted"))); });
  const t = await verifyTurnstile({ env, token: "tok", form: "signup", timeoutMs: 20, fetchImpl: slow });
  assert.equal(t.ok, false); assert.equal(t.reason, "turnstile_vendor_error");
  const bad = await verifyTurnstile({ env, token: "tok", form: "signup", fetchImpl: async () => ({ ok: true, status: 200, json: async () => { throw new Error("no"); } }) });
  assert.equal(bad.ok, false);
  assert.equal(JSON.stringify([t, bad]).includes("test-secret-value"), false);
});

test("oversized token refuses before network", async () => {
  let calls = 0;
  const r = await verifyTurnstile({ env, token: "x".repeat(4097), form: "signup", fetchImpl: async () => { calls++; } });
  assert.equal(r.ok, false); assert.equal(calls, 0);
});
