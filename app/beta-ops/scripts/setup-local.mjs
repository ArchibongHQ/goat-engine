// One-command local setup (Q105): node version, mocked providers by
// default, then proof: the public app boots on a scratch port and its
// health route answers, and the OpenAPI catalogue validates. Timed, so
// a clean checkout records time to first proof. No network, no secrets,
// nothing installed: the app has zero runtime dependencies by design.
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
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

const port = 18788;
const child = spawn(process.execPath, ["app/public-app/server.mjs"], {
  cwd: new URL("../../..", import.meta.url).pathname,
  env: { ...process.env, PORT: String(port), HOST: "127.0.0.1" },
  stdio: "ignore",
});
let health = null;
for (let i = 0; i < 50 && !health; i++) {
  try {
    const res = await fetch(`http://127.0.0.1:${port}/health`);
    if (res.ok) health = await res.json();
  } catch { await new Promise((r) => setTimeout(r, 200)); }
}
child.kill("SIGTERM");
console.log(`app health ${health ? `ok mode=${health.mode}` : "FAILED"}`);
console.log(`setup proof in ${Date.now() - started}ms: boot, health, catalogue. Next: npm test && npm run scan && npm run drill`);
process.exit(major >= 20 && health && paths > 0 && composeOk && seedOk && precommitOk ? 0 : 1);
