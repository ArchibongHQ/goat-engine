// One-command local setup (Q105): node version, mocked providers by
// default, then proof: the public app boots on a scratch port and its
// health route answers, and the OpenAPI catalogue validates. Timed, so
// a clean checkout records time to first proof. No network, no secrets,
// nothing installed: the app has zero runtime dependencies by design.
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { adapterStatus, missingConfig, syntheticSeedCheck } from "../src/ops-security.mjs";
import { buildCatalogue } from "../src/catalogue.mjs";

const started = Date.now();
const major = Number(process.versions.node.split(".")[0]);
console.log(`node ${process.versions.node} ${major >= 20 ? "ok" : "TOO OLD, need 20+"}`);
console.log("providers (names only):", JSON.stringify(adapterStatus(process.env)));
console.log(`unconfigured env names (local placeholder mode): ${missingConfig(process.env).join(", ") || "none"}`);

// Q105 remainder shape: local Postgres compose, synthetic seed and
// pre-commit scan are present and fail closed, without Docker here.
const root = new URL("../../..", import.meta.url).pathname;
const localCompose = readFileSync(root + "deploy/docker-compose.local.yml", "utf8");
const composeOk = localCompose.includes("127.0.0.1:54329:5432")
  && localCompose.includes("${POSTGRES_PASSWORD:?")
  && !/POSTGRES_PASSWORD:\s*["']?[A-Za-z0-9]{8,}/.test(localCompose);
console.log(`local postgres compose ${composeOk ? "ok localhost-only, password required" : "FAILED"}`);
const seedOk = syntheticSeedCheck([{ email: "seed@example.invalid" }]).ok
  && !syntheticSeedCheck([{ email: "real@person.example.org" }]).ok;
console.log(`synthetic seed ${seedOk ? "ok example.invalid only" : "FAILED"}`);
const precommitOk = readFileSync(root + ".pre-commit-config.yaml", "utf8").includes("qa-writing-scan");
console.log(`pre-commit scan ${precommitOk ? "ok qa-writing-scan wired" : "FAILED"}`);

const catalogue = buildCatalogue();
const paths = Object.keys(catalogue.paths).length;
console.log(`openapi catalogue ok: ${paths} paths, version ${catalogue.openapi}`);

// Fail closed like the fresh-boot proof: a fixed port lets a stranger
// answer health while our child dies, and spreading the caller shell
// lets a production mode, the live-vendor flag, vendor keys or real
// state paths reach a no-spend setup boot. Free port per run, child
// env allowlisted to PATH plus temp state paths, health must be the
// local no-money shape from a child still alive, hung calls time
// out, and the SIGTERM stop must exit 0.
const port = await new Promise((resolve, reject) => {
  const probe = createServer();
  probe.once("error", reject);
  probe.listen(0, "127.0.0.1", () => {
    const free = probe.address().port;
    probe.close(() => resolve(free));
  });
});
const stateDir = mkdtempSync(join(tmpdir(), "goat-setup-state-"));
const child = spawn(process.execPath, ["app/main.mjs"], {
  cwd: new URL("../../..", import.meta.url).pathname,
  env: {
    PATH: process.env.PATH, HOST: "127.0.0.1", PORT: String(port),
    GOAT_STORAGE_MODE: "local-development",
    GOAT_LOCAL_DB: join(stateDir, "local-db.json"),
    GOAT_PAYMENTS_STORE_PATH: join(stateDir, "payments.json"),
    GOAT_BOARD_DIR: join(stateDir, "board"),
    GOAT_RUNS_DIR: join(stateDir, "runs"),
  },
  stdio: "ignore",
});
let exited = null;
child.on("exit", (code, signal) => { exited = { code, signal }; });
let health = null;
for (let i = 0; i < 50 && !health && !exited; i++) {
  try {
    const res = await fetch(`http://127.0.0.1:${port}/health`, { signal: AbortSignal.timeout(1000) });
    if (res.ok) {
      const body = await res.json();
      await new Promise((r) => setTimeout(r, 250));
      if (!exited && body.ok === true && body.mode === "local-development"
        && body.envMode === "local" && body.money === false) health = body;
      else break;
    }
  } catch { await new Promise((r) => setTimeout(r, 200)); }
}
let stopOk = false;
if (!exited) {
  child.kill("SIGTERM");
  stopOk = await Promise.race([
    new Promise((r) => child.on("exit", (code) => r(code === 0))),
    new Promise((r) => setTimeout(() => { child.kill("SIGKILL"); r(false); }, 10000)),
  ]);
}
rmSync(stateDir, { recursive: true, force: true });
console.log(`app health ${health ? `ok mode=${health.mode}` : "FAILED"}`);
console.log(`setup proof in ${Date.now() - started}ms: boot, health, catalogue. Next: npm test && npm run scan && npm run drill`);
process.exit(major >= 20 && health && stopOk && paths > 0 && composeOk && seedOk && precommitOk ? 0 : 1);
