// Independent adversarial review tests, slice6 Q01 to Q44.
// Contract under test, from README.md and src/index.mjs comments:
// PII residual fails closed and nothing personal is sent, quota
// spends cannot double-spend under concurrency, RLS pooled context
// dies at checkin, a late fingerprint proves nothing and is refused,
// and reconciliation reports every mismatch and never adjusts.
// Each test names one way a bad input could slip past those claims.
// A failing test here is a bug report against src, not a test to relax.
import test from "node:test";
import assert from "node:assert/strict";
import * as lp from "../src/index.mjs";

// Q05 PII residual: the strip must not leave reconstructable personal data.

const noLeak = (r, ...leaks) => {
  if (r.blocked) { assert.equal(r.send, null); return; }
  for (const leak of leaks)
    assert.ok(!r.send.toLowerCase().includes(leak.toLowerCase()),
      `leaked ${JSON.stringify(leak)} in ${JSON.stringify(r.send)}`);
};

test("pii: profile name in different case is still stripped", () => {
  noLeak(lp.stripForFallback({
    text: "i am adaeze example, why did this pick lose?",
    profile: { name: "Adaeze Example" },
  }), "adaeze", "example");
});

test("pii: first name alone from the profile is still personal", () => {
  noLeak(lp.stripForFallback({
    text: "Adaeze here, why did this pick lose?",
    profile: { name: "Adaeze Example" },
  }), "Adaeze");
});

test("pii: dotted phone and dotted card numbers do not survive", () => {
  noLeak(lp.stripForFallback({ text: "call 0801.234.5678 please" }), "0801", "5678");
  noLeak(lp.stripForFallback({ text: "card 4242.4242.4242.4242" }), "4242");
});

test("pii: obfuscated email with bracketed at and dot does not survive", () => {
  noLeak(lp.stripForFallback({ text: "mail adaeze [at] example [dot] com" }),
    "adaeze", "example");
});

test("pii: fullwidth at sign and unicode digits do not survive", () => {
  noLeak(lp.stripForFallback({ text: "mail adaeze＠example.com" }), "adaeze");
  noLeak(lp.stripForFallback({ text: "call ０８０１２３４５６７８" }), "０８０１");
});

test("pii: numeric profile values are stripped, not skipped", () => {
  noLeak(lp.stripForFallback({
    text: "my account id is 99887766, why?",
    profile: { userId: 99887766 },
  }), "99887766");
});

test("pii: IBAN is stripped whole, not just its digit groups", () => {
  noLeak(lp.stripForFallback({ text: "pay GB29 NWBK 6016 1331 9268 19" }),
    "GB29", "NWBK", "6016", "9268");
});

test("pii: handle with a dotted suffix leaves no suffix behind", () => {
  noLeak(lp.stripForFallback({ text: "@adaeze.example why did it lose?" }),
    "adaeze", "example");
});

test("pii: proof log never carries raw text even when blocked or clean", () => {
  const r = lp.stripForFallback({
    text: "Adaeze Example adaeze@example.com 0801 234 5678",
    profile: { name: "Adaeze Example" },
  });
  assert.equal(r.proof.rawSent, false);
  assert.ok(!JSON.stringify(r.proof).toLowerCase().includes("adaeze"));
});

// Q36 quota double spend: concurrency, replay, sign and type tricks.

test("quota: same idempotency key raced twice charges once", async () => {
  const q = new lp.AtomicQuota();
  q.grant({ idempotencyKey: "g1", userId: "u1", quota: "c", delta: 1 });
  const rs = await Promise.all([
    q.spend({ idempotencyKey: "s1", userId: "u1", quota: "c", delta: 1 }),
    q.spend({ idempotencyKey: "s1", userId: "u1", quota: "c", delta: 1 }),
  ]);
  assert.equal(rs.filter((r) => r.entry && !r.duplicate).length, 1);
  assert.equal(q.balance("u1", "c"), 0);
});

test("quota: a grant cannot jump ahead of an already queued spend", async () => {
  const q = new lp.AtomicQuota();
  const spend = q.spend({ idempotencyKey: "s1", userId: "u1", quota: "c", delta: 1 });
  q.grant({ idempotencyKey: "g1", userId: "u1", quota: "c", delta: 1 });
  const r = await spend;
  assert.ok(r.rejected, "spend queued before the grant must see the old balance");
  assert.equal(q.balance("u1", "c"), 1);
});

test("quota: replaying a rejected key after top-up charges at most once", async () => {
  const q = new lp.AtomicQuota();
  q.grant({ idempotencyKey: "g1", userId: "u1", quota: "c", delta: 1 });
  assert.ok((await q.spend({ idempotencyKey: "s1", userId: "u1", quota: "c", delta: 5 })).rejected);
  q.grant({ idempotencyKey: "g2", userId: "u1", quota: "c", delta: 10 });
  await q.spend({ idempotencyKey: "s1", userId: "u1", quota: "c", delta: 5 });
  const replay = await q.spend({ idempotencyKey: "s1", userId: "u1", quota: "c", delta: 5 });
  assert.equal(replay.duplicate, true);
  assert.equal(q.balance("u1", "c"), 6);
});

test("quota: negative and string deltas are refused, not sign-flipped", async () => {
  const q = new lp.AtomicQuota();
  assert.throws(() => q.grant({ idempotencyKey: "g1", userId: "u1", quota: "c", delta: -5 }));
  q.grant({ idempotencyKey: "g2", userId: "u1", quota: "c", delta: 10 });
  await assert.rejects(q.spend({ idempotencyKey: "s1", userId: "u1", quota: "c", delta: -1 }));
  await assert.rejects(q.spend({ idempotencyKey: "s2", userId: "u1", quota: "c", delta: "1" }));
  assert.equal(q.balance("u1", "c"), 10);
});

test("quota: missing idempotency key charges nothing", async () => {
  const q = new lp.AtomicQuota();
  q.grant({ idempotencyKey: "g1", userId: "u1", quota: "c", delta: 3 });
  await assert.rejects(q.spend({ userId: "u1", quota: "c", delta: 1 }));
  assert.equal(q.balance("u1", "c"), 3);
});

test("quota: one key raced across two users charges one user only", async () => {
  const q = new lp.AtomicQuota();
  q.grant({ idempotencyKey: "g1", userId: "u1", quota: "c", delta: 5 });
  q.grant({ idempotencyKey: "g2", userId: "u2", quota: "c", delta: 5 });
  await Promise.allSettled([
    q.spend({ idempotencyKey: "same", userId: "u1", quota: "c", delta: 1 }),
    q.spend({ idempotencyKey: "same", userId: "u2", quota: "c", delta: 1 }),
  ]);
  assert.equal(q.balance("u1", "c") + q.balance("u2", "c"), 9);
});

test("quota: a throwing spend does not poison the queue", async () => {
  const q = new lp.AtomicQuota();
  q.grant({ idempotencyKey: "g1", userId: "u1", quota: "c", delta: 2 });
  await assert.rejects(q.spend({ idempotencyKey: "g1", userId: "u1", quota: "c", delta: 1 }),
    /different payload/);
  const r = await q.spend({ idempotencyKey: "s1", userId: "u1", quota: "c", delta: 1 });
  assert.ok(r.entry);
  assert.equal(q.balance("u1", "c"), 1);
});

// Q35 RLS pooled: transaction-local context must die at checkin.

const seededRls = () => {
  const rls = new lp.RlsSimulator();
  rls.seed("passes", { id: "a", user_id: "user_a", note: "a-note" });
  rls.seed("passes", { id: "b", user_id: "user_b", note: "b-note" });
  return rls;
};

test("rls: checkout without a user id is refused", () => {
  const rls = seededRls();
  for (const u of [null, "", 0])
    assert.throws(() => rls.session("conn-1", u, (v) => v.select("passes")));
});

test("rls: nested checkout of a leased pooled connection is refused", () => {
  const rls = seededRls();
  assert.throws(() => rls.session("conn-1", "user_a",
    () => rls.session("conn-1", "user_b", (v) => v.select("passes"))), /leased/);
});

test("rls: pooled connection is reusable by the next user after a throw", () => {
  const rls = seededRls();
  assert.throws(() => rls.session("conn-1", "user_a", () => { throw new Error("boom"); }));
  const seen = rls.session("conn-1", "user_b", (v) => v.select("passes"));
  assert.deepEqual(seen.map((r) => r.id), ["b"]);
});

test("rls: updating own row cannot transfer ownership to another user", () => {
  const rls = seededRls();
  assert.throws(() => rls.session("conn-1", "user_a",
    (v) => v.update("passes", "a", { user_id: "user_b" })), /denied|WITH CHECK/);
  assert.deepEqual(
    rls.session("conn-1", "user_a", (v) => v.select("passes")).map((r) => r.id), ["a"]);
});

test("rls: a view escaped from its session is dead after checkin", () => {
  const rls = seededRls();
  const escaped = rls.session("conn-1", "user_b", (v) => v);
  assert.throws(() => escaped.select("passes"));
  assert.throws(() => escaped.insert("passes", { id: "esc", user_id: "user_b" }));
});

test("rls: async session holds the pooled lease until it settles", async () => {
  const rls = seededRls();
  let release;
  const pending = rls.session("conn-1", "user_a", async (v) => {
    await new Promise((res) => { release = res; });
    return v.select("passes");
  });
  assert.throws(() => rls.session("conn-1", "user_b", (v) => v.select("passes")), /leased/);
  release();
  assert.deepEqual((await pending).map((r) => r.id), ["a"]);
});

test("rls: rows returned by select are copies, not live store references", () => {
  const rls = seededRls();
  const row = rls.session("conn-1", "user_a", (v) => v.select("passes"))[0];
  row.user_id = "user_b";
  row.note = "tampered";
  const again = rls.session("conn-1", "user_a", (v) => v.select("passes"));
  assert.deepEqual(again.map((r) => [r.id, r.note]), [["a", "a-note"]]);
});

test("rls: cross-user delete is denied, not merely unimplemented", () => {
  const rls = seededRls();
  rls.session("conn-1", "user_b", (v) =>
    assert.equal(typeof v.delete, "function", "delete path must exist to be proven denied"));
  assert.throws(() => rls.session("conn-1", "user_b", (v) => v.delete("passes", "a")));
  assert.deepEqual(
    rls.session("conn-1", "user_a", (v) => v.select("passes")).map((r) => r.id), ["a"]);
});

test("rls: policy SQL refuses a hostile table name", () => {
  assert.throws(() => lp.rlsSql(["passes; DROP TABLE users; --"]), /bad table/);
});

// Q10 fingerprint late: timing proof must fail closed on bad clocks.

const BUNDLE = { date: "2026-12-16", picks: [{ id: "a", odds: 1.8 }] };
const KICKOFF = "2026-12-16T12:00:00Z";

test("fingerprint: publish exactly at kickoff is refused", () => {
  const fp = new lp.FingerprintProof();
  assert.equal(fp.publish("2026-12-16", BUNDLE,
    { firstKickoffAt: KICKOFF, at: KICKOFF }).ok, false);
});

test("fingerprint: offset timestamp that is late in UTC is refused", () => {
  const fp = new lp.FingerprintProof();
  assert.equal(fp.publish("2026-12-16", BUNDLE,
    { firstKickoffAt: KICKOFF, at: "2026-12-16T11:00:00-02:00" }).ok, false);
});

test("fingerprint: invalid or missing timestamps fail closed", () => {
  for (const args of [
    { firstKickoffAt: KICKOFF, at: "garbage" },
    { firstKickoffAt: "garbage", at: "2026-12-16T08:00:00Z" },
    { at: "2026-12-16T08:00:00Z" },
    { firstKickoffAt: KICKOFF },
  ]) {
    const fp = new lp.FingerprintProof();
    const r = fp.publish("2026-12-16", BUNDLE, args);
    assert.equal(r.ok, false, JSON.stringify(args));
  }
});

test("fingerprint: a second, different bundle for the same date is refused", () => {
  const fp = new lp.FingerprintProof();
  assert.equal(fp.publish("2026-12-16", BUNDLE,
    { firstKickoffAt: KICKOFF, at: "2026-12-16T08:00:00Z" }).ok, true);
  const swap = fp.publish("2026-12-16", { date: "2026-12-16", picks: [{ id: "b" }] },
    { firstKickoffAt: KICKOFF, at: "2026-12-16T09:00:00Z" });
  assert.equal(swap.ok, false, "published fingerprint must be immutable per date");
  assert.equal(fp.score("2026-12-16", BUNDLE, { won: 1 },
    { at: "2026-12-16T22:00:00Z" }).ok, true);
});

test("fingerprint: bundle whose own date disagrees is refused", () => {
  const fp = new lp.FingerprintProof();
  assert.equal(fp.publish("2026-12-16", { date: "2026-12-20", picks: [] },
    { firstKickoffAt: KICKOFF, at: "2026-12-16T08:00:00Z" }).ok, false);
});

test("fingerprint: scoring twice with different results is refused", () => {
  const fp = new lp.FingerprintProof();
  fp.publish("2026-12-16", BUNDLE, { firstKickoffAt: KICKOFF, at: "2026-12-16T08:00:00Z" });
  assert.equal(fp.score("2026-12-16", BUNDLE, { won: 1 },
    { at: "2026-12-16T22:00:00Z" }).ok, true);
  assert.equal(fp.score("2026-12-16", BUNDLE, { won: 0 },
    { at: "2026-12-16T23:00:00Z" }).ok, false);
});

test("fingerprint: score with an invalid timestamp fails closed", () => {
  const fp = new lp.FingerprintProof();
  fp.publish("2026-12-16", BUNDLE, { firstKickoffAt: KICKOFF, at: "2026-12-16T08:00:00Z" });
  assert.equal(fp.score("2026-12-16", BUNDLE, { won: 1 }, { at: "garbage" }).ok, false);
});

test("fingerprint: bundle mutated after publish no longer scores", () => {
  const fp = new lp.FingerprintProof();
  const bundle = { date: "2026-12-16", picks: [{ id: "a" }] };
  fp.publish("2026-12-16", bundle, { firstKickoffAt: KICKOFF, at: "2026-12-16T08:00:00Z" });
  bundle.picks.push({ id: "late" });
  assert.equal(fp.score("2026-12-16", bundle, { won: 1 },
    { at: "2026-12-16T22:00:00Z" }).ok, false);
});

// Q23 reconciliation mismatch: every difference reported, none adjusted.

test("recon: one kobo of amount mismatch is not clean", () => {
  const r = lp.reconcile([{ ref: "r1", amountKobo: 100 }], [{ ref: "r1", amountKobo: 101 }]);
  assert.equal(r.clean, false);
  assert.equal(r.amountMismatch.length, 1);
});

test("recon: currency mismatch at equal amount is not clean", () => {
  const r = lp.reconcile(
    [{ ref: "r1", amountKobo: 100, currency: "NGN" }],
    [{ ref: "r1", amountKobo: 100, currency: "USD" }]);
  assert.equal(r.clean, false);
  assert.deepEqual(r.matched, []);
});

test("recon: rows with no reference on either side never match", () => {
  const r = lp.reconcile([{ amountKobo: 100 }], [{ amountKobo: 100 }]);
  assert.equal(r.clean, false);
  assert.deepEqual(r.matched, []);
});

test("recon: fractional kobo is a mismatch, not a match", () => {
  const r = lp.reconcile([{ ref: "r1", amountKobo: 100.5 }], [{ ref: "r1", amountKobo: 100.5 }]);
  assert.equal(r.clean, false);
});

test("recon: failed remote status against local success is not clean", () => {
  const r = lp.reconcile(
    [{ ref: "r1", amountKobo: 100, status: "success" }],
    [{ ref: "r1", amountKobo: 100, status: "failed" }]);
  assert.equal(r.clean, false);
  assert.deepEqual(r.matched, []);
});

test("recon: duplicate remote ref with a different amount stays unclean", () => {
  const r = lp.reconcile([{ ref: "r1", amountKobo: 100 }],
    [{ ref: "r1", amountKobo: 999 }, { ref: "r1", amountKobo: 100 }]);
  assert.equal(r.clean, false);
  assert.equal(r.duplicates.length, 1);
});

test("recon: webhook with missing amounts never grants entitlement", () => {
  const r = lp.webhookAmountCheck({
    order: { ref: "r1" }, webhook: { ref: "r1", currency: "NGN" } });
  assert.equal(r.ok, false);
  assert.match(r.action, /hold entitlement/);
});

test("recon: webhook fractional or negative amount never grants entitlement", () => {
  for (const amountKobo of [100.5, -100, 0]) {
    const r = lp.webhookAmountCheck({
      order: { ref: "r1", amountKobo }, webhook: { ref: "r1", amountKobo, currency: "NGN" } });
    assert.equal(r.ok, false, `amount ${amountKobo}`);
  }
});

test("recon: webhook string amount is held, not coerced", () => {
  const r = lp.webhookAmountCheck({
    order: { ref: "r1", amountKobo: 100 },
    webhook: { ref: "r1", amountKobo: "100", currency: "NGN" } });
  assert.equal(r.ok, false);
});

test("recon: pending row with an unparseable date is polled, not dropped", () => {
  const rows = [{ ref: "r1", status: "pending", createdAt: "garbage" }];
  assert.deepEqual(lp.pendingToPoll(rows, { now: Date.now() }).map((r) => r.ref), ["r1"]);
});

test("recon: pending boundary is strict and future rows wait", () => {
  const now = Date.parse("2026-12-16T08:10:00Z");
  assert.deepEqual(lp.pendingToPoll(
    [{ ref: "edge", status: "pending", createdAt: "2026-12-16T08:00:00Z" },
     { ref: "future", status: "pending", createdAt: "2026-12-16T09:00:00Z" }],
    { now }), []);
});
