#!/usr/bin/env node
// Usage: LEDGER_KEY=... node src/cli.mjs <bundle.json>
// Exit 1 when any item FAILs. INSUFFICIENT exits 0 but proven=false:
// the live gate in each result still has to happen in the real run.
import { readFileSync } from "node:fs";
import { evaluateBundle } from "./engine.mjs";

const path = process.argv[2];
if (!path) { console.error("usage: node src/cli.mjs <bundle.json>"); process.exit(2); }
const bundle = JSON.parse(readFileSync(path, "utf8"));
const out = evaluateBundle(bundle, { ledgerKey: process.env.LEDGER_KEY || null });
console.log(JSON.stringify(out, null, 2));
process.exit(out.results.some((r) => r.status === "FAIL") ? 1 : 0);
