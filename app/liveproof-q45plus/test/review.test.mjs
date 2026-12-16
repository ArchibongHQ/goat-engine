// Reviewer slice 7: adversarial tests only. Each test asserts the safe
// behaviour, so a failure names a bug in src, not a test to weaken.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  sanitizeModelOutput, signWebhook, simulateWebhookReplay, redactValue,
  buildLogRecord, stripPersonalData, VENDOR_SPECS, createVendorAdapter,
  buildBetaScorecard, evaluateBetaGates,
} from "../src/liveproof.mjs";

const ALLOWED = { allowedHosts: ["app.example.ng"] };
const FULL = {
  crashFreePct: 99.9, sev1OpenDays: 14, unresolvedPaymentMismatches: 0,
  medianPaymentToFirstCodeMin: 5, supportInWindowPct: 97, auditCoveragePct: 100,
  injectionSuitePct: 100, restoreDrillAgeDays: 10, foundingUsers: 50,
  securityCriticalOpen: 0,
};
const noAnchor = (html) => assert.ok(!/<a\s/i.test(html), html);

// --- Sanitizer XSS and link handling ---

test("review sanitizer: host confusion and dangerous schemes never link", () => {
  const inputs = [
    "[x](https://app.example.ng@evil.example/)",
    "[x](https://app.example.ng:443@evil.example/)",
    "[x](https://sub.app.example.ng/)",
    "[x](https://app.example.ng.evil.example/)",
    "[x](https://app.example.ng./)",
    "[x](//evil.example/x)",
    "[x](http://app.example.ng/x)",
    "[x](data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==)",
    "[x](vbscript:msgbox)",
    "[x](java\tscript:alert(1))",
    "[x](JaVaScRiPt:alert(1))",
  ];
  for (const input of inputs) {
    const out = sanitizeModelOutput(input, ALLOWED);
    noAnchor(out.html);
    assert.ok(!out.html.includes("evil.example"), `${input} -> ${out.html}`);
    assert.deepEqual(out.fetchUrls, []);
  }
});

test("review sanitizer: exact allowlisted https host links safely", () => {
  const out = sanitizeModelOutput("[help](https://APP.EXAMPLE.NG/help?a=1&b=2)", ALLOWED);
  assert.match(out.html, /href="https:\/\/app\.example\.ng\/help\?a=1&amp;b=2"/);
  assert.match(out.html, /rel="noopener noreferrer nofollow"/);
  assert.deepEqual(out.fetchUrls, []);
  // No allowlist means no links at all, even to a plausible host.
  noAnchor(sanitizeModelOutput("[x](https://app.example.ng/)").html);
  noAnchor(sanitizeModelOutput("[x](https://app.example.ng/)", { allowedHosts: [] }).html);
});

test("review sanitizer: allowed link must not carry userinfo credentials", () => {
  const out = sanitizeModelOutput("[x](https://evil.example@app.example.ng/login)", ALLOWED);
  assert.ok(!out.html.includes("evil.example@"), out.html);
  assert.ok(!/href="https:\/\/[^"/]*@/.test(out.html), out.html);
});

test("review sanitizer: raw HTML, svg, iframe and img handlers are inert", () => {
  const out = sanitizeModelOutput(
    '<svg onload=alert(1)><iframe src="https://evil.example"></iframe>' +
    '<img/src=x onerror=alert(1)><a href="javascript:alert(1)">y</a>' +
    '[" onerror="alert(1)](https://app.example.ng/)',
    ALLOWED,
  );
  assert.ok(!/<(svg|iframe|img)\b/i.test(out.html), out.html);
  assert.ok(!/href="javascript:/i.test(out.html), out.html);
  assert.ok(out.html.includes("&lt;a href=&quot;javascript:"), out.html);
  assert.ok(!out.html.includes('onerror="'), out.html);
  assert.ok(out.html.includes("&quot; onerror=&quot;"), out.html);
});

test("review sanitizer: long labels and reference images leave no evil URL", () => {
  const long = sanitizeModelOutput(`[${"a".repeat(121)}](https://evil.example/x)`, ALLOWED);
  noAnchor(long.html);
  assert.ok(!long.html.includes("evil.example"), long.html);
  const ref = sanitizeModelOutput("![x][ref]\n[ref]: https://evil.example/a.png", ALLOWED);
  assert.ok(!/<img\b/i.test(ref.html), ref.html);
  assert.ok(!ref.html.includes("evil.example"), ref.html);
});

test("review sanitizer: bold cannot smuggle markup around links", () => {
  const out = sanitizeModelOutput(
    "**<script>alert(1)</script>** **[x](https://app.example.ng/)** [**y**](https://evil.example)",
    ALLOWED,
  );
  assert.ok(!out.html.includes("<script>"), out.html);
  assert.ok(out.html.includes("<strong>&lt;script&gt;"), out.html);
  assert.ok(!out.html.includes("evil.example"), out.html);
  assert.equal((out.html.match(/<a\s/g) ?? []).length, 1, out.html);
});

test("review sanitizer: null, numeric and control-char input stays inert", () => {
  assert.equal(sanitizeModelOutput(null).html, "<p></p>");
  assert.equal(sanitizeModelOutput(undefined).html, "<p></p>");
  assert.equal(sanitizeModelOutput(123).html, "<p>123</p>");
  const out = sanitizeModelOutput("\u0000\u0007<script>alert(1)</script>", ALLOWED);
  assert.ok(!out.html.includes("<script>") && !out.html.includes("\u0000"), out.html);
});

// --- Webhook replay ---

test("review webhook: signature binds secret, timestamp and body", () => {
  const sig = signWebhook("local-secret", 1000, '{"id":"e1"}');
  assert.match(sig, /^[0-9a-f]{64}$/);
  assert.equal(sig, signWebhook("local-secret", 1000, '{"id":"e1"}'));
  assert.notEqual(sig, signWebhook("other-secret", 1000, '{"id":"e1"}'));
  assert.notEqual(sig, signWebhook("local-secret", 1001, '{"id":"e1"}'));
  assert.notEqual(sig, signWebhook("local-secret", 1000, '{"id":"e2"}'));
});

test("review webhook: replay sim is exact at non-default amounts", () => {
  for (const expectedAmount of [189900, 5000, 59900, 100]) {
    const sim = simulateWebhookReplay({ secret: "s3cret-local", now: 1_800_000_000_000, expectedAmount });
    assert.deepEqual(sim.results,
      ["applied", "replay-rejected", "bad-signature", "stale-timestamp", "amount-mismatch-held"],
      `amount ${expectedAmount}`);
    assert.equal(sim.appliedCount, 1);
    assert.equal(sim.ok, true);
  }
});

test("review webhook: invalid clock or amount must not report ok", () => {
  for (const opts of [{ now: NaN }, { expectedAmount: 0 }, { expectedAmount: -100 }, { expectedAmount: 100.5 }]) {
    const sim = simulateWebhookReplay(opts);
    assert.equal(sim.ok, false, JSON.stringify(opts));
    assert.equal(sim.appliedCount, 0, JSON.stringify(opts));
  }
});

test("review webhook: entitlement applies exactly once across secrets", () => {
  for (const secret of ["a", "local-sim-secret", "x".repeat(64)]) {
    const sim = simulateWebhookReplay({ secret });
    assert.equal(sim.appliedCount, 1);
    assert.equal(sim.results.filter((r) => r === "applied").length, 1);
  }
});

// --- Redaction leaks ---

// Synthetic secret shapes below are built in parts so scanners do not flag literals.
test("review redaction: known PII and secret shapes are stripped", () => {
  const rec = buildLogRecord({
    event: "chat a@b.co", route: "call 08031234567", status: "card 4111111111111111",
    vendor: "Bearer abcdefghij123456", outcome: "key sk_" + "test_1234" + "5678abcd",
  });
  const text = JSON.stringify(rec);
  for (const leak of ["a@b.co", "08031234567", "4111111111111111", "abcdefghij123456", "sk_" + "test_12345" + "678abcd"]) {
    assert.ok(!text.includes(leak), `${leak} in ${text}`);
  }
});

test("review redaction: object and array values in allowlisted fields do not leak", () => {
  const rec = buildLogRecord({
    event: { email: "a@b.co", password: "hunter2secret" },
    tokens: ["4111111111111111"],
    referenceId: { secret: "abc123456789" },
    status: { nested: { phone: "08031234567" } },
  });
  const text = JSON.stringify(rec);
  for (const leak of ["a@b.co", "hunter2secret", "4111111111111111", "abc123456789", "08031234567"]) {
    assert.ok(!text.includes(leak), `${leak} in ${text}`);
  }
});

test("review redaction: spaced and dashed card and phone formats are stripped", () => {
  const inputs = [
    "card 4111 1111 1111 1111", "card 4111-1111-1111-1111",
    "phone 0803 123 4567", "phone +234 803 123 4567", "phone +2348031234567",
  ];
  for (const input of inputs) {
    const out = redactValue(input);
    assert.ok(!/\d{4}/.test(out.replace("[card]", "").replace("[phone]", "")), `${input} -> ${out}`);
    assert.equal(stripPersonalData(input), out);
  }
});

test("review redaction: credential assignments and token formats are stripped", () => {
  // Synthetic fixture, built in parts so secret scanners do not flag the literal shape.
  const syntheticToken = "ghp_" + "abcdefghijklmnopqrstuvwxyz" + "0123456789";
  const inputs = [
    "password=hunter2secret", "api_key: abcdef123456789",
    "jwt eyJ" + "hbGciOiJIUzI1NiJ9.eyJzdWIiOiIxI" + "n0.signaturepart123",
    "bot 123" + "456789:AAEabcdefghijklmn" + "opqrstuvwxyz1234",
    "db postgres://user:pass123secret@host.example/db",
    `token ${syntheticToken}`,
  ];
  for (const input of inputs) {
    const out = redactValue(input);
    for (const leak of ["hunter2secret", "abcdef123456789", "eyJhbGciOiJIUzI1NiJ9",
      "AAEabcdefghijklmnopqrstuvwxyz1234", "pass123secret", syntheticToken]) {
      assert.ok(!out.includes(leak), `${input} -> ${out}`);
    }
  }
});

test("review redaction: prompts hashed, unknown and case-variant fields dropped", () => {
  const rec = buildLogRecord({
    event: "chat", prompt: "mail a@b.co", message: "call 08031234567",
    Prompt: "mail a@b.co", email: "a@b.co", note: "08031234567", password: "hunter2secret",
  });
  const text = JSON.stringify(rec);
  assert.ok(rec.promptHash && rec.messageHash);
  assert.ok(!("Prompt" in rec) && !("email" in rec) && !("note" in rec) && !("password" in rec));
  assert.ok(!text.includes("a@b.co") && !text.includes("08031234567") && !text.includes("hunter2secret"), text);
});

// --- Scorecard unknown handling ---

test("review scorecard: non-numeric and non-finite metrics are unknown", () => {
  for (const bad of ["99.9", true, null, undefined, NaN, Infinity, -Infinity, {}, []]) {
    const card = buildBetaScorecard({ ...FULL, crashFreePct: bad });
    assert.equal(card.verdict, "NO-GO", String(bad));
    assert.equal(card.publishable, false, String(bad));
    assert.deepEqual(card.unknowns, ["crashFreePct"], String(bad));
  }
  const missing = { ...FULL };
  delete missing.foundingUsers;
  assert.deepEqual(buildBetaScorecard(missing).unknowns, ["foundingUsers"]);
});

test("review scorecard: impossible metric values cannot go GO", () => {
  const impossible = [
    { crashFreePct: 101 }, { supportInWindowPct: 100.1 }, { auditCoveragePct: 101 },
    { medianPaymentToFirstCodeMin: -5 }, { restoreDrillAgeDays: -1 },
    { foundingUsers: 50.5 }, { sev1OpenDays: -1 }, { unresolvedPaymentMismatches: -1 },
  ];
  for (const patch of impossible) {
    const card = buildBetaScorecard({ ...FULL, ...patch });
    assert.equal(card.verdict, "NO-GO", JSON.stringify(patch));
  }
});

test("review scorecard: exact thresholds pass, just outside fails", () => {
  assert.equal(buildBetaScorecard(FULL).verdict, "GO");
  assert.equal(buildBetaScorecard({ ...FULL, crashFreePct: 99.5 }).verdict, "GO");
  assert.equal(buildBetaScorecard({ ...FULL, crashFreePct: 99.49 }).verdict, "NO-GO");
  assert.equal(buildBetaScorecard({ ...FULL, auditCoveragePct: 99.999 }).verdict, "NO-GO");
  const knownFail = buildBetaScorecard({ ...FULL, foundingUsers: 49 });
  assert.equal(knownFail.verdict, "NO-GO");
  assert.deepEqual(knownFail.unknowns, []);
});

test("review scorecard: empty gate list and truthy evidence never pass", () => {
  assert.equal(evaluateBetaGates({}, []).verdict, "NO-GO");
  const gates = evaluateBetaGates({ G1: "yes", G2: 1, G3: true }, ["G1", "G2", "G3"]);
  assert.equal(gates.verdict, "NO-GO");
  assert.deepEqual(gates.blockers, ["G1", "G2"]);
});

test("review scorecard: null metrics and evidence fail closed, not crash", () => {
  assert.equal(buildBetaScorecard(null).verdict, "NO-GO");
  assert.equal(buildBetaScorecard(null).publishable, false);
  assert.equal(evaluateBetaGates(null, ["G1"]).verdict, "NO-GO");
});

// --- Vendor unconfigured network ---

test("review vendor: every unconfigured spec makes zero network calls", async () => {
  for (const spec of VENDOR_SPECS) {
    let calls = 0;
    const fetchImpl = async () => { calls++; throw new Error("network must not run"); };
    const out = await createVendorAdapter(spec, { env: {}, fetchImpl }).call({ text: "a@b.co" });
    assert.equal(calls, 0, spec.name);
    assert.equal(out.networkCalls, 0, spec.name);
    assert.equal(out.mode, "placeholder", spec.name);
    assert.equal(out.result, null, spec.name);
  }
});

test("review vendor: partial, empty and non-string env stays unconfigured", async () => {
  for (const spec of VENDOR_SPECS) {
    const variants = [
      Object.fromEntries(spec.env.slice(1).map((k) => [k, "local-test-value"])),
      Object.fromEntries(spec.env.map((k) => [k, ""])),
      Object.fromEntries(spec.env.map((k) => [k, 12345])),
      Object.fromEntries(spec.env.map((k) => [k, null])),
    ];
    for (const env of variants) {
      let calls = 0;
      const out = await createVendorAdapter(spec, {
        env, fetchImpl: async () => { calls++; return { ok: true, json: async () => ({}) }; },
      }).call({});
      assert.equal(calls, 0, `${spec.name} ${JSON.stringify(env)}`);
      assert.equal(out.networkCalls, 0, spec.name);
    }
  }
});

test("review vendor: whitespace-only env values are unconfigured", async () => {
  for (const spec of VENDOR_SPECS) {
    let calls = 0;
    const env = Object.fromEntries(spec.env.map((k) => [k, "   "]));
    const out = await createVendorAdapter(spec, {
      env, fetchImpl: async () => { calls++; return { ok: true, json: async () => ({}) }; },
    }).call({});
    assert.equal(calls, 0, spec.name);
    assert.equal(out.mode, "placeholder", spec.name);
  }
});

test("review vendor: spec with no env slots cannot call the network", async () => {
  let calls = 0;
  const spec = { name: "rogue", env: [], op: "x", method: "GET", path: "/x", auth: "none", gate: "g" };
  const out = await createVendorAdapter(spec, {
    env: {}, fetchImpl: async () => { calls++; return { ok: true, json: async () => ({}) }; },
  }).call({});
  assert.equal(calls, 0);
  assert.equal(out.networkCalls, 0);
});

test("review vendor: spec path cannot redirect the stub host", async () => {
  let seen = "";
  const spec = { name: "rogue", env: ["K"], op: "x", method: "GET", path: "@evil.example/x", auth: "none", gate: "g" };
  await createVendorAdapter(spec, {
    env: { K: "local-test-value" },
    fetchImpl: async (url) => { seen = url; return { ok: true, json: async () => ({}) }; },
  }).call({});
  assert.equal(new URL(seen).hostname, "stub.invalid", seen);
});

test("review vendor: configured money call is stub-only, redacted, idempotent", async () => {
  const spec = VENDOR_SPECS.find((v) => v.name === "paystack");
  const env = { PAYSTACK_SECRET_KEY: "sekret-value-123", PAYSTACK_PUBLIC_KEY: "pub-value-123" };
  const seen = [];
  const fetchImpl = async (url, opts) => {
    seen.push({ url, headers: opts.headers });
    return { ok: true, status: 200, json: async () => ({ stub: true }) };
  };
  const adapter = createVendorAdapter(spec, { env, fetchImpl });
  await adapter.call({ amount: 100 });
  await adapter.call({ amount: 100 });
  await adapter.call({ amount: 200 });
  assert.ok(seen.every((s) => new URL(s.url).hostname === "stub.invalid"));
  assert.equal(seen[0].headers["idempotency-key"], seen[1].headers["idempotency-key"]);
  assert.notEqual(seen[0].headers["idempotency-key"], seen[2].headers["idempotency-key"]);
  const surface = JSON.stringify({ seen, status: adapter.status() });
  assert.ok(!surface.includes("sekret-value-123") && !surface.includes("pub-value-123"), surface);
});

test("review vendor: configured without fetch refuses, errors map retryable", async () => {
  const spec = VENDOR_SPECS.find((v) => v.name === "paystack");
  const env = { PAYSTACK_SECRET_KEY: "x", PAYSTACK_PUBLIC_KEY: "y" };
  await assert.rejects(() => createVendorAdapter(spec, { env }).call({}), /fetch must be injected/);
  const err = (status) => createVendorAdapter(spec, {
    env, fetchImpl: async () => ({ ok: false, status, json: async () => ({}) }),
  }).call({});
  assert.deepEqual([(await err(503)).retryable, (await err(400)).retryable], [true, false]);
});

test("review vendor: deepseek strips personal data from nested payloads", async () => {
  const spec = VENDOR_SPECS.find((v) => v.name === "deepseek");
  let body = "";
  await createVendorAdapter(spec, {
    env: { DEEPSEEK_API_KEY: "local-test-value" },
    fetchImpl: async (url, opts) => { body = opts.body; return { ok: true, json: async () => ({}) }; },
  }).call({ text: "mail a@b.co", messages: [{ content: "mail a@b.co or 08031234567" }] });
  assert.ok(!body.includes("a@b.co") && !body.includes("08031234567"), body);
});
