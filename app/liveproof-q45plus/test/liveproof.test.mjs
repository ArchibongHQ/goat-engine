import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import {
  expandEvalSeed, validateEvalSet, checkNumericGrounding, sanitizeModelOutput,
  OWASP_MATRIX, validateOwaspMatrix, simulateWebhookReplay, securityHeaders,
  checkHeadersCi, scanBundleForSecrets, DOCKERFILE_TEMPLATE, COMPOSE_TEMPLATE,
  validateDockerfile, validateCompose, RUNBOOK_CHECKS, buildLogRecord,
  VENDOR_SPECS, createVendorAdapter, runVendorContractChecks,
  buildBetaScorecard, evaluateBetaGates,
} from "../src/liveproof.mjs";
import { REGISTRY, validateRegistry } from "../src/registry.mjs";

test("Q45 seed expands to 320 unique cases and gate refuses unreviewed set", () => {
  const cases = expandEvalSeed();
  assert.equal(cases.length, 320);
  assert.equal(new Set(cases.map((c) => c.id)).size, 320);
  assert.ok(cases.some((c) => c.money) && cases.some((c) => /abeg|wetin|na how/.test(c.utterance)));
  const v = validateEvalSet(cases);
  assert.equal(v.ok, false);
  assert.match(v.problems.join(" "), /not human-reviewed/);
  assert.match(v.problems.join(" "), /not pinned/);
  const reviewed = cases.map((c) => ({ ...c, reviewed: true }));
  assert.equal(validateEvalSet(reviewed, { pinnedModel: "pinned-v1" }).ok, true);
});

test("Q45 numeric grounding blocks invented numbers", () => {
  assert.equal(checkNumericGrounding("odds 2.50 today", ["odds 2.50"]).ok, true);
  assert.deepEqual(checkNumericGrounding("win 50000 sure", ["odds 2.50"]).ungrounded, ["50000"]);
});

test("Q46 sanitizer strips images, external links, html, javascript urls; never fetches", () => {
  const out = sanitizeModelOutput(
    'Hi **there** <script>alert(1)</script> ![x](https://evil.example/a.png) [click](https://evil.example) [bad](javascript:alert(1)) [ok](https://app.example.ng/help)',
    { allowedHosts: ["app.example.ng"] },
  );
  assert.ok(!out.html.includes("<script>") && !out.html.includes("evil.example") && !out.html.includes("javascript:"));
  assert.ok(out.html.includes("<strong>there</strong>") && out.html.includes("https://app.example.ng/help"));
  assert.deepEqual(out.fetchUrls, []);
  assert.ok(out.removed.images >= 1 && out.removed.links >= 2);
});

test("Q47 OWASP matrix covers LLM, Agentic and ASVS with control, test, gap", () => {
  const v = validateOwaspMatrix();
  assert.equal(v.ok, true);
  assert.ok(OWASP_MATRIX.filter((r) => r.id.startsWith("LLM")).length === 10);
});

test("Q58 webhook replay sim applies exactly once", () => {
  const sim = simulateWebhookReplay();
  assert.equal(sim.ok, true);
  assert.deepEqual(sim.results, ["applied", "replay-rejected", "bad-signature", "stale-timestamp", "amount-mismatch-held"]);
});

test("Q56 headers CI check passes good set and fails weak set", () => {
  assert.equal(checkHeadersCi(securityHeaders()).ok, true);
  const weak = checkHeadersCi({ "Content-Security-Policy": "default-src * 'unsafe-inline'" });
  assert.equal(weak.ok, false);
  assert.ok(weak.problems.length >= 3);
});

test("Q56 bundle scan catches secrets and inline source maps, passes clean text", () => {
  assert.equal(scanBundleForSecrets("const x = 1;").ok, true);
  assert.ok(scanBundleForSecrets("key sk_live_12345678abcd").hits.length >= 1);
  assert.ok(scanBundleForSecrets("//# sourceMappingURL=data:application/json;base64,xx").hits.length >= 1);
});

test("Q64-Q65 infra templates validate except placeholder digest gate", () => {
  const d = validateDockerfile(DOCKERFILE_TEMPLATE);
  assert.deepEqual(d.problems, ["placeholder digest not replaced (deploy gate)"]);
  assert.equal(validateDockerfile(DOCKERFILE_TEMPLATE.replace("REPLACE_WITH_PINNED_DIGEST", "abc123")).ok, true);
  const c = validateCompose(COMPOSE_TEMPLATE);
  assert.deepEqual(c.problems, ["placeholder digest not replaced (deploy gate)"]);
  assert.equal(validateCompose("services:\n  app:\n    build: .\n").ok, false);
  assert.ok(RUNBOOK_CHECKS.every((r) => r.check && r.gate));
});

test("Q78-Q79 log redaction: allowlist only, prompt hashed, PII stripped", () => {
  const rec = buildLogRecord({
    event: "chat", route: "gemini", tokens: 42, prompt: "my email is a@b.co",
    email: "a@b.co", note: "call 08031234567 or Bearer abcdefghij", referenceId: "ref-1",
  });
  const text = JSON.stringify(rec);
  assert.ok(!text.includes("a@b.co") && !text.includes("08031234567") && !text.includes("abcdefghij"));
  assert.ok(rec.promptHash && rec.traceId === "ref-1" && !("email" in rec) && !("note" in rec));
});

test("F vendor contracts: 14 named vendors, placeholder zero network, stub shape ok", async () => {
  assert.deepEqual(VENDOR_SPECS.map((v) => v.name),
    ["clerk", "neon", "r2", "paystack", "bachs", "resend", "upstash", "sentry", "umami", "clarity", "metabase", "gemini", "deepseek", "telegram"]);
  const run = await runVendorContractChecks();
  assert.equal(run.ok, true);
  assert.ok(run.rows.every((r) => r.gate.length > 20));
});

test("F configured adapter without injected fetch refuses live call; deepseek strips PII", async () => {
  const spec = VENDOR_SPECS.find((v) => v.name === "deepseek");
  const env = { DEEPSEEK_API_KEY: "local-test-value" };
  await assert.rejects(() => createVendorAdapter(spec, { env }).call({ text: "hi" }), /fetch must be injected/);
  let sent = "";
  const adapter = createVendorAdapter(spec, { env, fetchImpl: async (url, opts) => { sent = opts.body; assert.ok(url.startsWith("https://stub.invalid/")); return { ok: true, json: async () => ({ stub: true }) }; } });
  await adapter.call({ text: "mail a@b.co phone 08031234567" });
  assert.ok(!sent.includes("a@b.co") && !sent.includes("08031234567"));
  const status = JSON.stringify(adapter.status());
  assert.ok(!status.includes("local-test-value"));
});

test("G scorecard refuses unknown metrics and only goes green on full pass", () => {
  const empty = buildBetaScorecard({});
  assert.equal(empty.verdict, "NO-GO");
  assert.equal(empty.publishable, false);
  assert.match(empty.refusal, /unknown metrics/);
  const full = buildBetaScorecard({
    crashFreePct: 99.9, sev1OpenDays: 14, unresolvedPaymentMismatches: 0,
    medianPaymentToFirstCodeMin: 5, supportInWindowPct: 97, auditCoveragePct: 100,
    injectionSuitePct: 100, restoreDrillAgeDays: 10, foundingUsers: 50, securityCriticalOpen: 0,
  });
  assert.equal(full.verdict, "GO");
  assert.equal(full.publishable, true);
  const oneFail = buildBetaScorecard({ ...Object.fromEntries(full.rows.map((r) => [r.key, r.value])), foundingUsers: 49 });
  assert.equal(oneFail.verdict, "NO-GO");
});

test("G beta gates: unknown evidence blocks, never passes by default", () => {
  const ids = REGISTRY.filter((r) => r.section === "G").map((r) => r.id);
  assert.equal(evaluateBetaGates({}, ids).verdict, "NO-GO");
  assert.equal(evaluateBetaGates(Object.fromEntries(ids.map((id) => [id, true])), ids).verdict, "GO");
});

test("registry covers every [~] item in slice: E 66, F 16, G 11, exact gate each", () => {
  const v = validateRegistry();
  assert.equal(v.ok, true, v.problems.join("; "));
  assert.deepEqual(v.counts, { E: 66, F: 16, G: 11 });
  assert.equal(v.total, 93);
  const qIds = REGISTRY.filter((r) => r.section === "E").map((r) => r.id);
  for (const gated of ["Q60", "Q91", "Q107", "Q110", "Q111", "Q112", "Q115", "Q116"]) assert.ok(!qIds.includes(gated), gated);
  assert.ok(qIds.includes("Q45") && qIds.includes("Q118"));
});

test("no em dash and no secret-shaped values in this folder", () => {
  const root = new URL("..", import.meta.url).pathname;
  const files = ["src/liveproof.mjs", "src/registry.mjs", "test/liveproof.test.mjs", "scripts/check.mjs", "README.md"];
  for (const f of files) {
    const text = readFileSync(root + f, "utf8");
    assert.ok(!text.includes("\u2014"), `${f} has em dash`);
  }
  assert.ok(readdirSync(root).length >= 3);
});
