// Adversarial review tests: confirm replay and tamper resistance, quota
// double-charge resistance, credential smuggling resistance, deferred
// promises charging nothing, and Corners 10 staying a kept specialist
// category while shadow rows are stripped. Fixtures only.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import * as P from "./promises.mjs";

const fx = JSON.parse(readFileSync(new URL("./fixtures.json", import.meta.url)));
const mappingTable = P.createMappingTable({ version: 1, entries: fx.mappingEntries });
const ctx = { bundleLegs: fx.legs, fixtures: fx.fixtures, mappingTable, researchSources: fx.researchSources, killSwitchOpen: false };
const mk = (bal = 10, over = {}) => {
  const ledger = P.createQuotaLedger({ u1: bal, u2: bal });
  return { ledger, r: P.createPromiseRunner({ quotaLedger: ledger, ctx: { ...ctx, ...over } }) };
};
const exec = (r, tool, args, key, userId = "u1") => {
  const prev = r.preview(tool, args);
  assert.equal(prev.status, "confirm-required", JSON.stringify(prev));
  return r.execute(tool, args, { card: prev.card, userId, idempotencyKey: key });
};
const SECRET = "hunter2-secret";
const noSecret = (v) => assert.ok(!JSON.stringify(v).includes(SECRET), JSON.stringify(v));
const cornerLeg = { fixtureId: "fx-corner", fixture: "Alpha vs Beta", market: "Corners Over 8.5", odds: 1.9, lbEv: 0.5, storyAligned: true };

// --- Confirm card replay and tamper -----------------------------------------

test("review: tampering any card field without the hash is refused, uncharged", () => {
  const { ledger, r } = mk();
  const args = { legs: fx.legs, parts: 2 };
  const { card } = r.preview("splitSlip", args);
  for (const bad of [
    { ...card, id: "other-id" },
    { ...card, expiresAt: card.expiresAt + 1e9 },
    { ...card, preview: { tool: "splitSlip", promise: 2, quotaCost: 0 } },
    { ...card, argsHash: P.argsHash("splitSlip", { legs: fx.legs.slice(0, 1) }) },
    { ...card, tool: "research" },
  ]) {
    const out = r.execute("splitSlip", args, { card: bad, userId: "u1", idempotencyKey: "t" + Math.random() });
    assert.equal(out.status, "confirm-refused", JSON.stringify(out));
    assert.equal(out.quotaCharged, 0);
  }
  assert.equal(ledger.balance("u1"), 10);
});

test("review: recomputing the unsigned card hash must not forge or resurrect a card", () => {
  const { r } = mk();
  const args = { legs: fx.legs };
  const { card } = r.preview("splitSlip", args);
  assert.equal(r.execute("splitSlip", args, { card, userId: "u1", idempotencyKey: "f1" }).status, "ok");
  // Attacker edits id and expiry, then recomputes the public hash algorithm.
  const forged = { ...card, id: "forged-id", expiresAt: Date.now() + 1e12 };
  const { cardHash, ...rest } = forged;
  forged.cardHash = createHash("sha256").update(P.canonical(rest)).digest("hex");
  const replay = r.execute("splitSlip", args, { card: forged, userId: "u1", idempotencyKey: "f2" });
  assert.equal(replay.status, "confirm-refused", JSON.stringify(replay));
  // A card that was never previewed must not execute either.
  const selfMinted = { id: "self", tool: "splitSlip", argsHash: P.argsHash("splitSlip", args), preview: {}, issuedAt: 0, expiresAt: Date.now() + 1e9 };
  selfMinted.cardHash = createHash("sha256").update(P.canonical(selfMinted)).digest("hex");
  const out = r.execute("splitSlip", args, { card: selfMinted, userId: "u1", idempotencyKey: "f3" });
  assert.equal(out.status, "confirm-refused", JSON.stringify(out));
});

test("review: args hash binds exact args, no value collisions", () => {
  assert.notEqual(P.argsHash("t", { a: undefined }), P.argsHash("t", { a: null }));
  assert.notEqual(P.argsHash("t", { a: NaN }), P.argsHash("t", { a: Infinity }));
  assert.notEqual(P.argsHash("t", { a: [1, undefined] }), P.argsHash("t", { a: [1, null] }));
});

test("review: a card issued for one user must not execute or charge another", () => {
  const { ledger, r } = mk();
  const args = { topic: "form" };
  const { card } = r.preview("research", args);
  const out = r.execute("research", args, { card, userId: "u2", idempotencyKey: "u2k" });
  assert.notEqual(out.status, "ok", JSON.stringify(out));
  assert.equal(ledger.balance("u2"), 10);
});

test("review: replay after a failed attempt is refused; preview charges nothing", () => {
  const { ledger, r } = mk();
  const bad = { leg: fx.legs[0], candidate: fx.swapCandidateWrongStory, snapshotId: fx.snapshotId };
  const { card } = r.preview("swapMarket", bad);
  assert.equal(ledger.balance("u1"), 10);
  assert.equal(r.execute("swapMarket", bad, { card, userId: "u1", idempotencyKey: "r1" }).status, "failed");
  const again = r.execute("swapMarket", bad, { card, userId: "u1", idempotencyKey: "r2" });
  assert.equal(again.reason, "card-replayed");
  assert.equal(ledger.balance("u1"), 9);
});

// --- Quota double charge ------------------------------------------------------

test("review: same idempotency key on a different tool or args is not a free run", () => {
  const { ledger, r } = mk(5);
  assert.equal(exec(r, "splitSlip", { legs: fx.legs }, "same").quotaCharged, 1);
  const otherTool = exec(r, "research", { topic: "form" }, "same");
  assert.ok(!(otherTool.status === "ok" && otherTool.quotaCharged === 0), JSON.stringify(otherTool));
  const otherArgs = exec(r, "splitSlip", { legs: fx.legs.slice(0, 1) }, "same");
  assert.ok(!(otherArgs.status === "ok" && otherArgs.quotaCharged === 0), JSON.stringify(otherArgs));
  assert.ok(ledger.balance("u1") < 4 || otherTool.status !== "ok");
});

test("review: missing idempotency key must not make later runs free", () => {
  const { ledger, r } = mk(5);
  for (let i = 0; i < 3; i++) {
    const { card } = r.preview("research", { topic: "form" });
    const out = r.execute("research", { topic: "form" }, { card, userId: "u1" });
    assert.ok(!(out.status === "ok" && out.quotaCharged === 0), `run ${i}: ${JSON.stringify(out)}`);
  }
  assert.ok(ledger.balance("u1") <= 4);
});

test("review: exact retry charges once; other user with same key charges own balance", () => {
  const { ledger, r } = mk(5);
  assert.equal(exec(r, "research", { topic: "form" }, "dup").quotaCharged, 1);
  assert.equal(exec(r, "research", { topic: "form" }, "dup").quotaCharged, 0);
  assert.equal(ledger.balance("u1"), 4);
  assert.equal(exec(r, "research", { topic: "form" }, "dup", "u2").quotaCharged, 1);
  assert.equal(ledger.balance("u2"), 4);
});

test("review: schema, confirm and exhausted refusals charge nothing; free tool stays free", () => {
  const { ledger, r } = mk(0);
  assert.equal(r.preview("research", { topic: "form", extra: 1 }).status, "schema-refused");
  const { card } = r.preview("research", { topic: "form" });
  assert.equal(r.execute("research", { topic: "form" }, { card: { ...card, id: "x" }, userId: "u1", idempotencyKey: "s1" }).status, "confirm-refused");
  assert.equal(r.execute("research", { topic: "form" }, { card, userId: "u1", idempotencyKey: "s2" }).status, "quota-exhausted");
  const free = exec(r, "explainPick", { leg: fx.legs[0] }, "s3");
  assert.equal(free.status, "ok"); assert.equal(free.quotaCharged, 0);
  assert.equal(ledger.balance("u1"), 0);
});

// --- Credential smuggling -----------------------------------------------------

test("review: top-level credential fields refused for every tool, uncharged", () => {
  const { ledger, r } = mk();
  const bases = {
    buildTicket: { request: "2 legs" }, splitSlip: { legs: fx.legs },
    explainPick: { leg: fx.legs[0] }, research: { topic: "form" },
    convertCode: { legs: fx.legs.slice(0, 1), sourceBookmaker: "book-a", targetBookmaker: "book-b" },
  };
  for (const [tool, args] of Object.entries(bases))
    for (const field of ["credentials", "password", "Password", "session", "token", "apiKey", "auth"])
      assert.equal(r.preview(tool, { ...args, [field]: SECRET }).status, "schema-refused", `${tool}.${field}`);
  assert.equal(ledger.balance("u1"), 10);
});

test("review: credentials nested in legs are refused and never echoed", () => {
  const { r } = mk();
  const legs = [{ ...fx.legs[0], credentials: { password: SECRET }, session: SECRET }];
  const out = exec(r, "splitSlip", { legs }, "n1");
  assert.notEqual(out.status, "ok", JSON.stringify(out));
  noSecret(out);
  const deep = [{ ...fx.legs[0], meta: { password: SECRET } }];
  const out2 = exec(r, "reshapeSlip", { legs: deep, verb: "combine" }, "n2");
  assert.notEqual(out2.status, "ok", JSON.stringify(out2));
  noSecret(out2);
});

test("review: credentials nested in swap leg, candidate and convert legs are refused", () => {
  const { r } = mk();
  const swap = exec(r, "swapMarket", {
    leg: { ...fx.legs[0], password: SECRET },
    candidate: { ...fx.swapCandidate, apiKey: SECRET }, snapshotId: fx.snapshotId,
  }, "n3");
  assert.notEqual(swap.status, "ok", JSON.stringify(swap));
  noSecret(swap);
  const conv = exec(r, "convertCode", {
    legs: [{ ...fx.legs[0], session: SECRET }], sourceBookmaker: "book-a", targetBookmaker: "book-b",
  }, "n4");
  assert.notEqual(conv.status, "ok", JSON.stringify(conv));
  noSecret(conv);
});

test("review: prototype tool names are unknown tools, not a crash; no pollution", () => {
  const { r } = mk();
  for (const tool of ["__proto__", "constructor", "toString"])
    assert.throws(() => r.preview(tool, {}), /unknown tool/, tool);
  const legs = [JSON.parse(`{"fixtureId":"fx-1","market":"1X2","odds":1.8,"__proto__":{"polluted":"${SECRET}"}}`)];
  exec(r, "splitSlip", { legs }, "n5");
  assert.equal({}.polluted, undefined);
});

// --- Deferred promises charge nothing -----------------------------------------

// Test-change-reason: promise 7 left the deferral list on 17 Dec 2026
// (AI search day-one route); only 12 and 20 stay deferred.
test("review: deferred 12, 20 charge nothing, promise no date, registry agrees", () => {
  for (const n of [12, 20]) {
    const d = P.deferred(n);
    assert.equal(d.status, "deferred"); assert.equal(d.available, false);
    assert.equal(d.quotaCharged, 0);
    assert.ok(d.label && d.blocker, JSON.stringify(d));
    assert.ok(!/\d{4}-\d{2}-\d{2}/.test(d.label), d.label);
    assert.equal(P.PROMISES.find((p) => p.n === n).status, "gated");
  }
  const d = P.deferred(12); d.quotaCharged = 99; d.available = true;
  assert.equal(P.deferred(12).quotaCharged, 0);
  assert.equal(P.deferred(12).available, false);
  assert.notEqual(P.deferred(7).status, "deferred");
});

test("review: non-deferred or unknown promise numbers are not labelled deferred", () => {
  for (const n of [1, 5, 0, -7, 999, "7", null, undefined]) {
    let d;
    try { d = P.deferred(n); } catch { continue; }
    assert.notEqual(d.status, "deferred", `deferred(${String(n)}) = ${JSON.stringify(d)}`);
  }
});

test("review: attempting a deferred capability through the runner charges nothing", () => {
  const { ledger, r } = mk();
  assert.throws(() => r.preview("liveScores", {}), /unknown tool/);
  assert.equal(ledger.balance("u1"), 10);
});

// --- Corners 10 kept, shadow stripped --------------------------------------
// Test-change-reason: Corners 10 is an approved specialist category now,
// so the old shadow fence expectations are replaced, not weakened: the
// negative cases now target shadow and retired rows.

test("review: Corners 10 field is kept, empty stays empty and unpadded", () => {
  const s = P.specialistSlips({ specialist: fx.legs.slice(0, 1), corners: [cornerLeg] });
  assert.equal(s.corners.legs.length, 1);
  assert.match(s.corners.label, /specialist category/);
  const empty = P.specialistSlips({ corners: [] });
  assert.deepEqual(empty.corners.legs, []);
  assert.match(empty.corners.label, /empty.*never padded/i);
});

test("review: no promotion flag is needed for Corners 10", () => {
  for (const flag of ["false", "true", 1, {}, []])
    assert.equal(P.specialistSlips({ corners: [cornerLeg] }, { cornersPromoted: flag }).corners.legs.length, 1, String(flag));
});

test("review: corners legs inside the specialist slip are kept", () => {
  const s = P.specialistSlips({ specialist: [fx.legs[0], cornerLeg], corners: [cornerLeg] });
  assert.ok(/corner/i.test(JSON.stringify(s)), JSON.stringify(s));
});

test("review: Corners 10 category kept, shadow stripped, free trial has no slips", () => {
  const cats = P.slipCategories({ categories: [
    { category: "corners_10", name: "Corners 10", legs: [cornerLeg], copyText: "Corners Over 8.5 @1.9" },
    { category: "nonsenior", name: "NONSENIOR", legs: [cornerLeg] }] });
  assert.deepEqual(cats.categories.map((c) => c.name), ["Corners 10"]);
  assert.deepEqual(cats.shadowStripped.map((c) => c.name), ["NONSENIOR"]);
  assert.equal(cats.count, 1);
  const free = P.dailyReport({ signed: true, strongestCleanPick: cornerLeg,
    categories: [{ name: "Corners 10", legs: [cornerLeg] }] }, "free_trial");
  assert.deepEqual(free.categories, []);
  assert.deepEqual(free.slips, []);
  const paid = P.dailyReport({ signed: true, categories: [
    { name: "Corners 10", legs: [cornerLeg] },
    { name: "xG 10", legs: [cornerLeg] }] }, "jjc");
  assert.deepEqual(paid.categories.map((c) => c.name), ["Corners 10"]);
  assert.deepEqual(paid.shadowStripped.map((c) => c.name), ["xG 10"]);
});

test("review: ticket builder may return a corners leg from the bundle", () => {
  const { r } = mk(10, { bundleLegs: [cornerLeg, ...fx.legs] });
  const out = exec(r, "buildTicket", { request: "give me 1 leg" }, "c1");
  assert.equal(out.status, "ok");
  assert.equal(out.result.legs.length, 1);
});
