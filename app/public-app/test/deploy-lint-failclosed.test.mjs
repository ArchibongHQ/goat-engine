// D17: the lint gate must fail closed. It is the CI secret-pattern
// and forbidden-term gate, so a secret in a file type it skips, a
// secret shape it does not know, an empty scan or extra arguments
// must never read as clean. Secret-shaped fixtures are built by
// concatenation so this file itself stays clean under the gate.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { scanLint } from "../../scripts/lint.mjs";

const script = fileURLToPath(new URL("../../scripts/lint.mjs", import.meta.url));
const secret = "sk-proj-" + "A".repeat(24);

function makeTree(t, files) {
  const dir = mkdtempSync(join(tmpdir(), "goat-lint-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  for (const [name, content] of Object.entries(files)) {
    mkdirSync(join(dir, name, ".."), { recursive: true });
    writeFileSync(join(dir, name), content);
  }
  return dir;
}

test("clean tree scans and reports a non-zero count", (t) => {
  const dir = makeTree(t, { "a.mjs": "export const x = 1;\n", "b.yaml": "key: value\n" });
  const r = scanLint(dir);
  assert.equal(r.ok, true, r.problems.join("; "));
  assert.equal(r.scanned, 2);
});

test("secret in skipped file types and cases is refused", (t) => {
  for (const name of ["config.yaml", "page.html", "NOTE.MD", ".env", "style.css", "q.sql", "c.jsx", "d.ts"]) {
    const dir = makeTree(t, { [name]: `key = ${secret}\n` });
    const r = scanLint(dir);
    assert.equal(r.ok, false, name);
    assert.ok(!r.problems.join(" ").includes(secret), "value must not leak");
  }
});

test("wider secret shapes are refused", (t) => {
  const shapes = [
    "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
    "ghp_" + "B".repeat(30),
    "github_pat_" + "C".repeat(30),
    "AKIA" + "D".repeat(16),
    "xoxb-" + "1".repeat(12),
  ];
  for (const shape of shapes) {
    const dir = makeTree(t, { "a.mjs": `const k = "${shape}";\n` });
    assert.equal(scanLint(dir).ok, false, shape.slice(0, 12));
  }
});

test("unknown file type, symlink and invalid utf8 are refused", (t) => {
  const unknown = makeTree(t, { "data.zzz": "plain\n" });
  assert.equal(scanLint(unknown).ok, false, "unknown type");
  const linked = makeTree(t, { "real.mjs": "export const x = 1;\n" });
  // Windows hosts without SeCreateSymbolicLinkPrivilege refuse symlink
  // creation with EPERM. Assert symlink refusal whenever the host can
  // create one, and never hide a non-privilege error.
  let symlinkCreated = false;
  try {
    symlinkSync(join(linked, "real.mjs"), join(linked, "link.mjs"));
    symlinkCreated = true;
  } catch (e) {
    if (process.platform !== "win32" || e.code !== "EPERM") throw e;
  }
  if (symlinkCreated) {
    assert.equal(scanLint(linked).ok, false, "symlink");
  }
  const bad = makeTree(t, {});
  writeFileSync(join(bad, "a.mjs"), Buffer.from([0x66, 0x80, 0x81]));
  assert.equal(scanLint(bad).ok, false, "invalid utf8");
});

test("empty or missing tree is refused, never clean", (t) => {
  const empty = makeTree(t, {});
  assert.equal(scanLint(empty).ok, false);
  assert.equal(scanLint(join(empty, "nope")).ok, false);
});

test("binary assets are exempt but do not count as scanned", (t) => {
  const dir = makeTree(t, { "a.mjs": "export const x = 1;\n" });
  writeFileSync(join(dir, "logo.png"), Buffer.from([0x89, 0x50, 0x4e, 0x47]));
  const r = scanLint(dir);
  assert.equal(r.ok, true, r.problems.join("; "));
  assert.equal(r.scanned, 1);
});

test("CLI refuses extra arguments", () => {
  const r = spawnSync(process.execPath, [script, "extra"], { encoding: "utf8" });
  assert.notEqual(r.status, 0);
  assert.match(r.stderr, /no arguments/);
});
