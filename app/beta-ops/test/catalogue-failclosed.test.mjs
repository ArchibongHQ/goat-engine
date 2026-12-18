import { test } from "node:test";
import assert from "node:assert/strict";
import { buildCatalogue } from "../src/catalogue.mjs";

const admin = {
  method: "GET",
  path: "/admin/audit",
  auth: "admin",
  tier: null,
  summary: "Immutable audit log viewer",
  idempotent: true,
};

test("honest routes still build, admin and webhook fences intact", () => {
  const cat = buildCatalogue([
    admin,
    { method: "POST", path: "/webhooks/paystack", auth: "webhook", tier: null, summary: "Signed webhook", idempotent: true },
    { method: "GET", path: "/reports/today", auth: "user", tier: "jjc", summary: "Daily report", idempotent: true },
    { method: "GET", path: "/health", auth: "public", tier: null, summary: "Liveness probe", idempotent: true },
  ]);
  assert.equal(cat.paths["/admin/audit"].get["x-auth"], "admin");
  assert.equal(cat.paths["/webhooks/paystack"].post["x-auth"], "webhook");
  assert.equal(cat.paths["/reports/today"].get["x-min-tier"], "jjc");
});

test("bad route list shape throws a named error, never crashes or passes empty", () => {
  for (const bad of [null, "routes", 42, {}, []]) {
    assert.throws(() => buildCatalogue(bad), /routes must be a non-empty list/);
  }
  for (const bad of [null, "GET /health", 42, []]) {
    assert.throws(() => buildCatalogue([bad]), /route 1 must be an object/);
  }
});

test("auth must be a known fence, and admin and webhook paths must carry theirs", () => {
  for (const auth of [undefined, null, "", "admn", "ADMIN", "none"]) {
    assert.throws(() => buildCatalogue([{ ...admin, auth }]), /auth/);
  }
  assert.throws(() => buildCatalogue([{ ...admin, auth: "user" }]), /admin path/);
  assert.throws(() => buildCatalogue([{ ...admin, auth: "public" }]), /admin path/);
  assert.throws(
    () => buildCatalogue([{ method: "POST", path: "/webhooks/paystack", auth: "public", tier: null, summary: "Hook", idempotent: true }]),
    /webhook path/,
  );
  assert.throws(
    () => buildCatalogue([{ method: "GET", path: "/me", auth: "admin", tier: null, summary: "Me", idempotent: true }]),
    /admin auth/,
  );
});

test("method, path and summary must be exact and readable", () => {
  for (const method of [undefined, "", "get", "FETCH", "GET ", "GE T"]) {
    assert.throws(() => buildCatalogue([{ ...admin, method }]), /method/);
  }
  for (const path of [undefined, "", "admin/audit", "/admin audit", "/admin//audit", "/admin/audit?x=1", "/admin/{name", "/admin/{}", "__proto__"]) {
    assert.throws(() => buildCatalogue([{ ...admin, path }]), /path/);
  }
  for (const summary of [undefined, "", "   ", 42]) {
    assert.throws(() => buildCatalogue([{ ...admin, summary }]), /summary/);
  }
});

test("a proto path cannot pollute Object.prototype", () => {
  assert.throws(() => buildCatalogue([{ ...admin, path: "__proto__" }]), /path/);
  assert.equal({}.get, undefined);
  const cat = buildCatalogue([{ ...admin, path: "/admin/__proto__" }]);
  assert.equal(cat.paths["/admin/__proto__"].get["x-auth"], "admin");
  assert.equal({}.get, undefined);
});

test("tier and idempotent must be known values, tier only fences user routes", () => {
  for (const tier of [undefined, "", "gold", "JJC", 42]) {
    assert.throws(() => buildCatalogue([{ ...admin, tier }]), /tier/);
  }
  assert.throws(() => buildCatalogue([{ ...admin, tier: "jjc" }]), /tier/);
  assert.throws(
    () => buildCatalogue([{ method: "GET", path: "/health", auth: "public", tier: "jjc", summary: "Health", idempotent: true }]),
    /tier/,
  );
  for (const idempotent of [undefined, "yes", 1, null]) {
    assert.throws(() => buildCatalogue([{ ...admin, idempotent }]), /idempotent/);
  }
});
