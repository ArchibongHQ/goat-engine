import { test } from "node:test";
import assert from "node:assert/strict";
import { buildCatalogue } from "../src/catalogue.mjs";
import { ROUTES } from "../src/routes.mjs";

test("catalogue covers every route exactly once", () => {
  const cat = buildCatalogue();
  const ops = Object.values(cat.paths).reduce((n, p) => n + Object.keys(p).length, 0);
  assert.equal(ops, ROUTES.length);
  assert.equal(cat.openapi, "3.1.0");
});

test("webhook routes are marked webhook auth, admin routes admin auth", () => {
  const cat = buildCatalogue();
  assert.equal(cat.paths["/webhooks/paystack"].post["x-auth"], "webhook");
  assert.equal(cat.paths["/admin/audit"].get["x-auth"], "admin");
});

test("duplicate route is rejected", () => {
  assert.throws(() => buildCatalogue([ROUTES[0], ROUTES[0]]), /duplicate/);
});
