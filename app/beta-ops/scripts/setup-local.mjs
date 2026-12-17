// One-command local setup (Q105): node version, mocked providers by
// default, then proof: the public app boots on a scratch port and its
// health route answers, and the OpenAPI catalogue validates. Timed, so
// a clean checkout records time to first proof. No network, no secrets,
// nothing installed: the app has zero runtime dependencies by design.
import { spawn } from "node:child_process";
import { adapterStatus, missingConfig } from "../src/ops-security.mjs";
import { buildCatalogue } from "../src/catalogue.mjs";

const started = Date.now();
const major = Number(process.versions.node.split(".")[0]);
console.log(`node ${process.versions.node} ${major >= 20 ? "ok" : "TOO OLD, need 20+"}`);
console.log("providers (names only):", JSON.stringify(adapterStatus(process.env)));
console.log(`unconfigured env names (local placeholder mode): ${missingConfig(process.env).join(", ") || "none"}`);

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
process.exit(major >= 20 && health && paths > 0 ? 0 : 1);
