// Ops drills proof, 17 Dec 2026. Each test is a drill that used to be
// PARTIAL on paper: renderer policy, durable single-use, strict import
// schema, honest delete, conversion kill switch, help and report routes,
// OpenAPI behind admin auth, variance explainer, abuse owners.
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { renderSafeMarkdown } from "../../qqueue/ai-security/src/render.mjs";
import { ConfirmationStore } from "../../qqueue/ai-security/src/confirm.mjs";
import { validateScreenshotExtraction, renderSafe } from "../../chat-agent/src/chat-agent.mjs";
import { createConversionService, createKillSwitches, createQuotaLedger } from "../../conversion/src/service.js";
import { ABUSE_RULES } from "../../admin-ui/server.mjs";

test("Q46 one renderer policy: external label only, own link live", () => {
  const payload = '[x](https://evil.example) <img src=x onerror=alert(1)> [board](/board)';
  for (const html of [renderSafeMarkdown(payload), renderSafe(payload)]) {
    assert.ok(!html.includes("evil.example"), html);
    assert.ok(!html.includes("<img"), html);
    assert.ok(html.includes('href="/board"'), html);
  }
});

test("Q48 single-use survives restart with durable used store", () => {
  const dir = mkdtempSync(join(tmpdir(), "goat-confirm-"));
  try {
    const path = join(dir, "used.log");
    const key = "drill-key-not-a-secret";
    const first = new ConfirmationStore({ key, usedStorePath: path });
    const token = first.issue({ action: "board.publish", payload: { id: 1 }, actor: "peter" });
    assert.equal(first.redeem(token, { action: "board.publish", payload: { id: 1 }, actor: "peter" }).ok, true);
    // Restart: a fresh store over the same file refuses the replay.
    const restarted = new ConfirmationStore({ key, usedStorePath: path });
    assert.equal(restarted.redeem(token, { action: "board.publish", payload: { id: 1 }, actor: "peter" }).reason, "already-used");
    // Tampered payload on a fresh token fails the hash re-check.
    const t2 = restarted.issue({ action: "board.publish", payload: { id: 2 }, actor: "peter" });
    assert.equal(restarted.redeem(t2, { action: "board.publish", payload: { id: 3 }, actor: "peter" }).reason, "payload-mismatch");
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

test("Q49 strict extraction schema rejects extra fields and blanks", () => {
  assert.equal(validateScreenshotExtraction({ legs: [{ fixture: "A vs B", market: "Home Win", confidence: 0.9, evil: 1 }] }).ok, false);
  assert.equal(validateScreenshotExtraction({ legs: [{ fixture: "", market: "Home Win", confidence: 0.9 }] }).ok, false);
  assert.equal(validateScreenshotExtraction({ legs: [{ fixture: "A vs B", market: "  ", confidence: 0.9 }] }).ok, false);
  assert.equal(validateScreenshotExtraction({ legs: [{ fixture: "A vs B", market: "Home Win", confidence: 0.9 }], extra: 1 }).ok, false);
  const ok = validateScreenshotExtraction({ legs: [{ fixture: " A vs B ", market: "Home Win", confidence: 0.5 }] });
  assert.equal(ok.ok, true);
  assert.deepEqual(Object.keys(ok.legs[0]).sort(), ["confidence", "fixture", "market", "needsReview"]);
  assert.equal(ok.legs[0].needsReview, true);
});

test("Q63 kill switch stops adapter and global, quota untouched", async () => {
  const switches = createKillSwitches();
  const quota = createQuotaLedger({ u1: 5 });
  const svc = createConversionService({
    mappingTable: {}, registry: new Map(), quotaLedger: quota,
    sleeper: async () => {}, minDelayMs: 0, killSwitches: switches,
  });
  const req = { userId: "u1", idempotencyKey: "k1", sourceBookmaker: "a", targetBookmaker: "b", authMode: "logged-out", legs: [{ fixtureId: "f1", market: "Home Win" }] };
  switches.setAdapter("b", true);
  const killed = await svc.convert(req);
  assert.equal(killed.status, "adapter-killed");
  assert.equal(killed.quotaCharged, 0);
  assert.equal(quota.balance("u1"), 5);
  switches.setAdapter("b", false);
  switches.setGlobal(true);
  assert.equal((await svc.convert({ ...req, idempotencyKey: "k2" })).status, "adapter-killed");
  assert.equal(quota.balance("u1"), 5);
});

test("Q61 every abuse rule has the named solo-operator owner", () => {
  assert.ok(ABUSE_RULES.length >= 5);
  for (const rule of ABUSE_RULES) assert.equal(rule.owner, "Peter Archibong (ArchibongHQ)", rule.id);
});

async function boot(createApp, opts) {
  const server = createApp(opts);
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  return { server, base: `http://127.0.0.1:${server.address().port}` };
}

test("Q31 Q117 public help, explainer, signed-in report route", async () => {
  const { createApp } = await import("../../public-app/server.mjs");
  const { server, base } = await boot(createApp, { env: {} });
  try {
    const help = await (await fetch(`${base}/api/help`)).json();
    assert.equal(help.articles.length, 11); // referral help article added
    assert.ok(help.articles.every((a) => a.status === "published"));
    const explainer = await (await fetch(`${base}/api/explainer/accumulator-variance`)).json();
    assert.match(explainer.body, /multiplies/);
    const anon = await fetch(`${base}/api/support/report-problem`, {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ tag: "board", summary: "board missing" }),
    });
    assert.equal(anon.status, 401);
    const reg = await (await fetch(`${base}/api/auth/register`, {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ email: "drill@example.com", password: "drill-password-1", ageDeclared18: true }),
    })).json();
    const token = reg.token || reg.session?.token;
    assert.ok(token, JSON.stringify(reg).slice(0, 200));
    const report = await fetch(`${base}/api/support/report-problem`, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${token}` },
      body: JSON.stringify({ tag: "board", summary: "board missing" }),
    });
    assert.equal(report.status, 201);
    const badTag = await fetch(`${base}/api/support/report-problem`, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${token}` },
      body: JSON.stringify({ tag: "nope", summary: "x" }),
    });
    assert.equal(badTag.status, 422);
  } finally { server.close(); }
});

test("Q109 OpenAPI catalogue behind admin auth only", async () => {
  const { createApp } = await import("../../admin-ui/server.mjs");
  const { server, base } = await boot(createApp, { env: { ADMIN_UI_LOCAL_PASSWORD: "drill-password-1" } });
  try {
    assert.equal((await fetch(`${base}/api/openapi`)).status, 401);
    const login = async (role) => (await (await fetch(`${base}/api/auth/login`, {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ username: role, password: "drill-password-1" }),
    })).json()).token;
    const viewer = await login("viewer");
    assert.equal((await fetch(`${base}/api/openapi`, { headers: { authorization: `Bearer ${viewer}` } })).status, 403);
    const admin = await login("admin");
    const res = await fetch(`${base}/api/openapi`, { headers: { authorization: `Bearer ${admin}` } });
    assert.equal(res.status, 200);
    const spec = await res.json();
    assert.equal(spec.openapi, "3.1.0");
    assert.ok(Object.keys(spec.paths).length >= 30, Object.keys(spec.paths).length);
    assert.ok(!spec.info.title.includes("placeholder"));
  } finally { server.close(); }
});
