// DEPLOY65 + OPS41 code-buildable proof, 17 Dec 2026. Localhost only:
// strict DONE stays 34, these items stay BUILT until public proof.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { validateDeployConfig } from "../../../deploy/validate-config.mjs";
import { alertRoute, backupRestoreDrill, doraMetrics, restoreBackup, rollbackPlan } from "../src/ops-security.mjs";
import { boardWatchdog } from "../src/watchdog.mjs";
import { localStatus } from "../scripts/status-local.mjs";
import { renderSafeMarkdown } from "../../qqueue/ai-security/src/render.mjs";
import { renderSafe } from "../../chat-agent/src/chat-agent.mjs";

const root = new URL("../../..", import.meta.url).pathname;
const read = (p) => readFileSync(root + p, "utf8");
const A = "sha256:" + "a".repeat(64), B = "sha256:" + "b".repeat(64);

test("docker and coolify config correct without a server, mutations refused", () => {
  const good = { dockerfile: read("deploy/Dockerfile"), compose: read("deploy/docker-compose.coolify.yml"), dockerignore: read(".dockerignore") };
  assert.deepEqual(validateDeployConfig(good), { ok: true, problems: [] });
  assert.equal(validateDeployConfig({ ...good, manifest: { image: `registry.example/web@${A}`, currentDigest: A, previousDigest: B } }).ok, true);
  for (const bad of [
    { ...good, dockerfile: good.dockerfile.replace("USER node", "USER root") },
    { ...good, compose: good.compose + "\n    ports: ['8788:8788']\n" },
    { ...good, manifest: { image: "registry.example/web:latest", currentDigest: A, previousDigest: A } },
    { ...good, manifest: { currentDigest: "sha256:" + "0".repeat(64), previousDigest: B } },
  ]) assert.equal(validateDeployConfig(bad).ok, false, JSON.stringify(bad.manifest ?? ""));
});

test("backup restore drill extracts to temp, tamper lands no plaintext", () => {
  const dir = mkdtempSync(join(tmpdir(), "goat-backup-"));
  try {
    const src = join(dir, "state.json");
    writeFileSync(src, JSON.stringify({ users: 7 }));
    const drill = backupRestoreDrill({ sourcePath: src, workDir: dir, key: Buffer.alloc(32, 9) });
    assert.equal(drill.ok, true); assert.equal(drill.checksumMatch, true);
    assert.match(drill.rtoScope, /not a real/);
    const badPath = join(dir, "must-not-exist.bin");
    const tampered = restoreBackup({ backupPath: drill.backupPath, key: Buffer.alloc(32, 9), expectedSha256: "0".repeat(64), restoredPath: badPath });
    assert.equal(tampered.ok, false); assert.equal(existsSync(badPath), false);
    const wrongKey = restoreBackup({ backupPath: drill.backupPath, key: Buffer.alloc(32, 1), restoredPath: badPath });
    assert.equal(wrongKey.ok, false); assert.equal(existsSync(badPath), false);
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

test("watchdog and paging shapes fail loud", () => {
  const now = new Date("2026-12-17T07:00:00+01:00");
  const base = { publishedAt: "2026-12-17T06:00:00+01:00", codes: [{ code: "A" }, { code: "B" }, { code: "C" }], ledgerFingerprint: "f", bundleFingerprint: "f" };
  assert.equal(boardWatchdog(base, { now }).severity, "ok");
  assert.match(boardWatchdog({ ...base, publishedAt: "2026-12-17T09:00:00+01:00" }, { now }).problems.join(), /future/);
  assert.deepEqual(["sev1", "sev2", "sev3", "sev9", undefined].map(alertRoute),
    ["page", "message", "digest", "page", "page"]);
});

test("dora and status local invent no number", () => {
  const d = doraMetrics({ deploys: 0, days: 0 });
  assert.deepEqual([d.deployFrequencyPerWeek, d.changeFailureRate, d.leadTimeHoursAvg], [null, null, null]);
  const s = localStatus(new Date("2026-12-17T20:00:00Z"));
  assert.match(s.generatedAtWat, /WAT$/);
  assert.ok(s.components.every((c) => c.state === "not monitored yet"));
  assert.ok(Object.values(s.dora).every((v) => v === "not measured"));
  assert.match(read("app/beta-ops/status.html"), /no live data/);
});

test("rollback needs two different pinned digests", () => {
  assert.equal(rollbackPlan({ currentDigest: A, previousDigest: B }).ok, true);
  for (const bad of [{ currentDigest: A, previousDigest: A }, { previousDigest: B },
    { currentDigest: "latest", previousDigest: B }, { currentDigest: A, previousDigest: "sha256:" + "0".repeat(64) }])
    assert.equal(rollbackPlan(bad).ok, false);
});

test("every ADR carries the five template fields", () => {
  const files = readdirSync(root + "docs/adr").filter((f) => /^000[1-8]-/.test(f));
  assert.equal(files.length, 8);
  for (const f of files) for (const field of ["Status:", "Context:", "Decision:", "Consequences:", "Revisit trigger:"])
    assert.ok(new RegExp(`^${field}`, "m").test(read("docs/adr/" + f)), `${f} missing ${field}`);
});

test("Q46 safe rendering never auto-fetches and mints no external target", () => {
  let fetches = 0;
  const realFetch = globalThis.fetch;
  globalThis.fetch = () => { fetches++; throw new Error("must not fetch"); };
  try {
    const payload = '![x](https://evil.example/a.png) [y](https://evil.example) <img src="https://evil.example/b.png"> <script src="https://evil.example/c.js"></script>';
    for (const html of [renderSafeMarkdown(payload), renderSafe(payload)]) {
      assert.ok(!/<[^>]*\ssrc\s*=/.test(html), html);  // escaped text is not an attribute
      assert.ok(!/href="https?:/.test(html), html);
    }
  } finally { globalThis.fetch = realFetch; }
  assert.equal(fetches, 0);
});

test("one-command setup proves compose, seed, pre-commit, boot", () => {
  const out = execFileSync(process.execPath, ["app/beta-ops/scripts/setup-local.mjs"], { cwd: root, encoding: "utf8", timeout: 30000 });
  for (const line of ["local postgres compose ok", "synthetic seed ok", "pre-commit scan ok", "app health ok"])
    assert.ok(out.includes(line), out);
});

test("CI baseline zero, actions SHA pinned, no deploy workflow", () => {
  const baseline = JSON.parse(read("files/tests/baseline.json"));
  assert.deepEqual(baseline.knownFailures, []);
  assert.ok(baseline.owner && baseline.recorded);
  const flows = readdirSync(root + ".github/workflows");
  assert.ok(!flows.some((f) => /deploy/i.test(f)), flows.join());
  for (const f of flows) {
    const y = read(".github/workflows/" + f);
    for (const m of y.matchAll(/uses:\s*([^\s#]+)/g))
      assert.match(m[1], /@[0-9a-f]{40}$/, `${f}: ${m[1]}`);
    assert.match(y, /permissions:\s*\n\s+contents: read/, f);
  }
  assert.match(read(".github/workflows/ci.yml"), /baseline_gate\.py/);
});
