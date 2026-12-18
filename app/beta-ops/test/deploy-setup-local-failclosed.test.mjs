// D14: one-command local setup must fail closed. It boots the public
// app as its proof, so a hostile caller shell (production mode, live
// vendor flag, real state paths) must never reach that boot, and a
// stranger already listening on the old fixed port must never be the
// process that answers health. Offline only, no vendor, no spend.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";

const root = new URL("../../..", import.meta.url).pathname;

function runSetup(env) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, ["app/beta-ops/scripts/setup-local.mjs"], {
      cwd: root, env, stdio: ["ignore", "pipe", "pipe"],
    });
    let out = "", err = "";
    child.stdout.on("data", (d) => { out += d; });
    child.stderr.on("data", (d) => { err += d; });
    const timer = setTimeout(() => { child.kill("SIGKILL"); reject(new Error("setup hung")); }, 30000);
    child.on("error", reject);
    child.on("exit", (code) => { clearTimeout(timer); resolve({ code, out, err }); });
  });
}

test("setup boot ignores production mode, live flag and real state paths", async () => {
  const dir = mkdtempSync(join(tmpdir(), "goat-setup-hostile-"));
  const sentinelDb = join(dir, "real-local-db.json");
  try {
    const { code, out } = await runSetup({
      ...process.env,
      GOAT_ENV: "production", NODE_ENV: "production",
      GOAT_ALLOW_LIVE_VENDORS: "1", GOAT_ALLOW_SIMULATE: "1",
      GEMINI_API_KEY: "fake-live-shaped-key-for-test",
      GOAT_LOCAL_DB: sentinelDb,
      GOAT_PAYMENTS_STORE_PATH: join(dir, "real-payments.json"),
      GOAT_BOARD_DIR: join(dir, "real-board"),
      GOAT_RUNS_DIR: join(dir, "real-runs"),
    });
    assert.equal(code, 0, out);
    assert.ok(out.includes("app health ok"), out);
    assert.equal(existsSync(sentinelDb), false, "setup boot touched the caller state path");
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

test("setup health never comes from a stranger on the old fixed port", async () => {
  let hits = 0;
  const stranger = createServer((req, res) => {
    hits++;
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ ok: true, mode: "local-beta", envMode: "local", money: false }));
  });
  await new Promise((resolve, reject) => {
    stranger.once("error", reject);
    stranger.listen(18788, "127.0.0.1", resolve);
  });
  try {
    const { code, out } = await runSetup({ ...process.env });
    assert.equal(code, 0, out);
    assert.ok(out.includes("app health ok"), out);
    assert.equal(hits, 0, "setup polled the stranger on the fixed port");
  } finally { await new Promise((r) => stranger.close(r)); }
});
