// ARCH-027: environment example drift check.
// Two checks. One, a discarded source name must not sit active in the
// root example, because a new operator would configure a dead source.
// Two, every active name is reported with whether any code, script or
// deploy file references it, so stale names are visible in numbers.
// This script reads names only. It never reads a real environment file.
// Usage: node scripts/audit-wave3/env-drift.mjs
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Discarded by the owner on 23 Dec 2026 when the endpoint list was cut:
// Apify Flashscore, the unused OpenWeather key, and OpenClaw. The legacy
// Kaggle key name was already marked unused in the example itself.
export const DISCARDED = [
  'OPENCLAW_GATEWAY_URL', 'OPENCLAW_TOKEN', 'OPENCLAW_AGENT_ID',
  'APIFY_TOKEN', 'APIFY_MAX_CALLS', 'OPENWEATHER_API_KEY', 'KAGGLE_KEY',
];

export function parseEnvExample(text) {
  const rows = [];
  for (const line of String(text).split(/\r?\n/)) {
    const match = line.match(/^(#\s*)?([A-Z][A-Z0-9_]*)=/);
    if (match) rows.push({ name: match[2], active: !match[1] });
  }
  return rows;
}

export function findDrift(rows, corpus) {
  const active = rows.filter((r) => r.active).map((r) => r.name);
  return {
    activeNames: active,
    discardedStillActive: active.filter((name) => DISCARDED.includes(name)),
    unreferenced: active.filter((name) => !corpus.includes(name)),
    referenced: active.filter((name) => corpus.includes(name)),
  };
}

function corpus(root) {
  const skip = new Set(['node_modules', '.git', 'oracle_imported']);
  const exts = /\.(mjs|js|ts|tsx|py|md|yml|yaml|toml|sh|json)$/;
  const parts = [];
  const walk = (dir, depth) => {
    if (depth > 6) return;
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      if (skip.has(entry.name)) continue;
      const path = join(dir, entry.name);
      if (entry.isDirectory()) walk(path, depth + 1);
      else if (exts.test(entry.name) && entry.name !== '.env.example' &&
               statSync(path).size < 600000) {
        parts.push(readFileSync(path, 'utf8'));
      }
    }
  };
  for (const dir of ['app', 'files', 'scripts', 'deploy', 'docs']) {
    try { walk(join(root, dir), 0); } catch { /* a missing folder is not drift */ }
  }
  return parts.join('\n');
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const root = process.cwd();
  const text = corpus(root);
  let failed = false;
  for (const file of ['.env.example', 'app/.env.example']) {
    const drift = findDrift(parseEnvExample(readFileSync(join(root, file), 'utf8')), text);
    console.log(`${file}: ${drift.activeNames.length} active names, ` +
      `${drift.referenced.length} referenced in code, ` +
      `${drift.unreferenced.length} unreferenced (${drift.unreferenced.join(', ') || 'none'}), ` +
      `${drift.discardedStillActive.length} discarded still active (${drift.discardedStillActive.join(', ') || 'none'})`);
    if (drift.discardedStillActive.length) failed = true;
  }
  console.log('Imported Oracle code is excluded from the reference scan. It is copied as supplied and is not operator configuration.');
  process.exitCode = failed ? 1 : 0;
}
