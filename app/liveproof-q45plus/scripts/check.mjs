// Local CI entry for slice 7. Exit 1 on any failure. No network, no keys.
// In real CI this same script runs, plus header checks against staging
// responses and bundle scans over built client assets.
import { readFileSync } from "node:fs";
import {
  expandEvalSeed, validateEvalSet, validateOwaspMatrix, simulateWebhookReplay,
  securityHeaders, checkHeadersCi, scanBundleForSecrets, DOCKERFILE_TEMPLATE,
  COMPOSE_TEMPLATE, validateDockerfile, validateCompose, runVendorContractChecks,
  buildBetaScorecard,
} from "../src/liveproof.mjs";
import { validateRegistry } from "../src/registry.mjs";

const rows = [];
const add = (name, ok, detail) => rows.push({ name, ok, detail });

const registry = validateRegistry();
add("registry 93 items with exact gates", registry.ok, JSON.stringify(registry.counts));
const evalSet = validateEvalSet(expandEvalSeed());
add("eval seed 320, gate refuses unreviewed", evalSet.total === 320 && !evalSet.ok, evalSet.problems.join("; "));
add("owasp matrix complete", validateOwaspMatrix().ok, `${validateOwaspMatrix().total} rows`);
add("webhook replay sim", simulateWebhookReplay().ok, simulateWebhookReplay().results.join(","));
add("security headers", checkHeadersCi(securityHeaders()).ok, "local header set");
const ownSource = readFileSync(new URL("../src/liveproof.mjs", import.meta.url), "utf8");
add("bundle secret scan on own source", scanBundleForSecrets(ownSource).ok, scanBundleForSecrets(ownSource).hits.join(",") || "clean");
add("dockerfile template", validateDockerfile(DOCKERFILE_TEMPLATE).problems.length === 1, validateDockerfile(DOCKERFILE_TEMPLATE).problems.join("; "));
add("compose template", validateCompose(COMPOSE_TEMPLATE).problems.length === 1, validateCompose(COMPOSE_TEMPLATE).problems.join("; "));
const vendors = await runVendorContractChecks();
add("vendor contracts 14 stubs", vendors.ok, vendors.rows.map((r) => r.vendor).join(","));
const card = buildBetaScorecard({});
add("scorecard unknown refusal", card.verdict === "NO-GO" && !card.publishable, card.refusal);

for (const r of rows) console.log(`${r.ok ? "PASS" : "FAIL"} ${r.name}: ${r.detail}`);
const failed = rows.filter((r) => !r.ok);
console.log(failed.length ? `${failed.length} failing` : "all checks pass (local only, live gates in registry)");
process.exit(failed.length ? 1 : 0);
