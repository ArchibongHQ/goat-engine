// D16: the client bundle secret scan must fail closed. It is the
// Q56 deploy gate over the bytes the public app actually serves, so
// an empty bundle, a partial bundle missing an asset, a blank or
// non-string asset, an unknown asset, a non-object bundle or extra
// CLI arguments must never report a clean scan. Offline only: no
// vendor, buy, phone or deploy step runs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { scanBundle, servedBundle } from "../../scripts/scan-client-bundle.mjs";

const script = fileURLToPath(new URL("../../scripts/scan-client-bundle.mjs", import.meta.url));

test("the served bundle still scans clean with all six assets", () => {
  const clean = scanBundle(servedBundle());
  assert.deepEqual(clean.problems, []);
  assert.equal(clean.ok, true);
  assert.equal(clean.assets, 6);
});

test("empty and partial bundles refuse instead of passing clean", () => {
  for (const assets of [{}, [], { "index.html": "<html>hi</html>" }]) {
    const r = scanBundle(assets);
    assert.equal(r.ok, false, JSON.stringify(assets));
    assert.match(r.problems.join(" "), /missing/);
  }
  const partial = servedBundle();
  delete partial["service-worker.js"];
  const r = scanBundle(partial);
  assert.equal(r.ok, false);
  assert.match(r.problems.join(" "), /missing asset: service-worker\.js/);
});

test("blank, non-string and unknown assets refuse, never throw", () => {
  const blank = { ...servedBundle(), "icon.svg": "  \n" };
  assert.equal(scanBundle(blank).ok, false);
  assert.match(scanBundle(blank).problems.join(" "), /icon\.svg: empty/);
  for (const bad of [null, undefined, "text", 42]) {
    const r = scanBundle(bad);
    assert.equal(r.ok, false, String(bad));
  }
  const nonString = { ...servedBundle(), "index.html": 42 };
  assert.equal(scanBundle(nonString).ok, false);
  assert.match(scanBundle(nonString).problems.join(" "), /index\.html: not text/);
  const unknown = { ...servedBundle(), "extra.js": "clean" };
  assert.equal(scanBundle(unknown).ok, false);
  assert.match(scanBundle(unknown).problems.join(" "), /unknown asset: extra\.js/);
});

test("a secret in a complete bundle still refuses", () => {
  const dirty = { ...servedBundle(), "index.html": "key " + "sk_" + "live_" + "1234567890abcdef" };
  assert.equal(scanBundle(dirty).ok, false);
});

test("CLI refuses extra arguments and still passes clean with none", () => {
  const bad = spawnSync(process.execPath, [script, "--bogus"], { encoding: "utf8" });
  assert.notEqual(bad.status, 0);
  assert.doesNotMatch(bad.stdout || "", /bundle-scan: ok/);
  assert.match(bad.stderr || "", /usage/);
  const good = spawnSync(process.execPath, [script], { encoding: "utf8" });
  assert.equal(good.status, 0, good.stderr);
  assert.match(good.stdout, /bundle-scan: ok assets=6/);
});
