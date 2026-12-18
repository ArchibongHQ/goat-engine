#!/usr/bin/env node
// Q56 CI check: scan a tree for secret-shaped strings. Exit 1 on any hit.
// Usage: node scripts/check-no-secrets.mjs [dir]
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { scanForSecrets } from "../src/headers.mjs";

const root = process.argv[2] ?? ".";
const skip = new Set(["node_modules", ".git"]);
const findings = [];
function walk(dir) {
  for (const name of readdirSync(dir)) {
    if (skip.has(name)) continue;
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path);
    else if (/\.(mjs|js|json|md|ya?ml|toml|txt)$/.test(name)) {
      findings.push(...scanForSecrets(readFileSync(path, "utf8"), path));
    }
  }
}
walk(root);
if (findings.length) {
  for (const f of findings) console.error(`${f.path}:${f.line} ${f.pattern}`);
  console.error(`no-secrets check FAILED: ${findings.length} finding(s)`);
  process.exit(1);
}
console.log("no-secrets check passed");
